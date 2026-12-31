"""Pages for use: opened in a frame and from disk, with every control tried."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import Job

FRAME = "allow-scripts allow-forms allow-modals"
POLICY = (
    f"sandbox {FRAME}; default-src 'none'; script-src http://localhost 'unsafe-inline'; "
    "style-src http://localhost 'unsafe-inline'; img-src http://localhost data:; "
    "form-action 'none'"
)
DESKTOP = {"name": "desktop", "width": 1280, "height": 800}
PHONE = {"name": "phone", "width": 390, "height": 844}

LESSON = """<!doctype html><html lang="en"><head><title>Lesson</title>
<meta name="viewport" content="width=device-width, initial-scale=1"></head><body><main>
<h1>Buses</h1>
<fieldset data-question="q1"><legend>Which route?</legend>
<label><input type="radio" name="q1" value="Route 5"> Route 5</label>
<label><input type="radio" name="q1" value="Route 7"> Route 7</label>
<button data-check disabled>Check</button><p data-result></p></fieldset>
<button id="again">Start again</button>
<button id="print" onclick="print()">Print</button>
<button id="nothing">Idle</button>
<a href="https://example.org">Elsewhere</a> <a href="#end">To the end</a>
<h2 id="end" style="margin-top:2000px">End</h2></main>
<script>
const box = document.querySelector('[data-question]'), out = box.querySelector('[data-result]');
const check = box.querySelector('[data-check]');
const choice = () => box.querySelector('input:checked');
box.onchange = () => { check.disabled = false; };
check.onclick = () => {
  out.dataset.result = choice().value === 'Route 5' ? 'right' : 'wrong';
  out.textContent = out.dataset.result;
};
document.getElementById('again').onclick = () => {
  if (choice()) { choice().checked = false; }
  check.disabled = true; out.dataset.result = ''; out.textContent = '';
};
</script></body></html>"""


def _browse(job: Job, page: str, view: str = "preview", **more: object) -> list[dict]:
    job.put("page.html", page)
    body = {"path": "page.html", "view": view, "viewports": [DESKTOP], **more}
    if view == "preview":
        body |= {"policy": POLICY, "frame": FRAME}
    return job.post("browse", **body)["visits"]


@pytest.mark.parametrize("view", ["preview", "file"])
def test_a_question_is_answered_in_the_page_itself(job: Job, view: str) -> None:
    question = '[data-question="q1"]'
    steps = [
        {"do": "read_text"},
        {"do": "expect_value", "target": f"{question} [data-result]", "value": "data-result="},
        {"do": "expect_value", "target": f"{question} input:checked", "value": "checked="},
        {"do": "check", "target": f'{question} [value="Route 7"]', "hidden": True},
        {"do": "click", "target": f"{question} [data-check]", "hidden": True},
        {"do": "expect_value", "target": f"{question} [data-result]", "value": "data-result=right"},
        {"do": "click", "target": "#not-there"},
        {"do": "read_text"},
        {"do": "reload"},
        {"do": "expect_value", "target": f"{question} [data-result]", "value": "data-result="},
        {"do": "check", "target": f'{question} [value="Route 5"]'},
        {"do": "expect_value", "target": f'{question} [value="Route 5"]', "value": "checked=true"},
        {"do": "click", "target": f"{question} [data-check]"},
        {"do": "expect_value", "target": f"{question} [data-result]", "value": "data-result=right"},
        {"do": "click", "target": f"{question} [data-hint]", "hidden": True},
    ]
    visit = _browse(job, LESSON, view, steps=steps)[0]
    wrong = {step["index"]: step["error"] for step in visit["steps"] if not step["ok"]}
    assert list(wrong) == [5, 6, 7], visit["steps"]
    assert "It is 'wrong'" in wrong[5] and "Not tried" in wrong[7]
    assert visit["title"] == "Lesson" and "Route 5" in visit["steps"][0]["text"]
    assert visit["failed_requests"] == [] and visit["console"] == []


@pytest.mark.parametrize("view", ["preview", "file", "site"])
def test_every_control_is_tried_by_mouse_and_by_keyboard(job: Job, view: str) -> None:
    desktop, phone = _browse(job, LESSON, view, operate=True, viewports=[DESKTOP, PHONE])
    tried = {(each["name"], each["by"]): each for each in desktop["controls"]}
    names = ["Route 5", "Route 7", "Check", "Start again", "Print", "Idle", "To the end"]
    assert set(tried) == {(name, by) for name in names for by in ("mouse", "keyboard")}
    assert {name for (name, _), each in tried.items() if not each["changed"]} == {"Idle"}
    assert not any(each["error"] for each in desktop["controls"]), desktop["controls"]
    assert {each["by"] for each in phone["controls"]} == {"mouse"}
    assert desktop["controls_left"] == [] and desktop["console"] == []


def test_what_goes_wrong_is_put_down_to_its_control(job: Job) -> None:
    page = """<!doctype html><title>x</title><h1>x</h1>
    <button onclick="nowhere()">Broken</button> <button onclick="h.hidden = !h.hidden">Fine</button>
    <div onclick="document.title = 'y'">Only by mouse</div> <a href="part-two.html">Part two</a>
    <button disabled>Never</button><p id=h>text</p><form><button>Send</button></form>"""
    visit = _browse(job, page, operate=True)[0]
    errors = {
        (each["name"], each["by"]): each["error"] for each in visit["controls"] if each["error"]
    }
    assert "nowhere is not defined" in errors["Broken", "mouse"]
    assert "cannot reach" in errors["Only by mouse", "keyboard"]
    assert "part-two.html, which is not there" in errors["Part two", "mouse"]
    assert "form-action" in errors["Send", "mouse"]
    assert not {"Fine"} & {name for name, _ in errors}
    assert visit["controls_left"] == ["Never"] and visit["console"] == []


def test_controls_behind_a_dialog_and_in_new_parts_are_found(job: Job) -> None:
    page = """<!doctype html><title>x</title><button id=o>Open</button><button id=l>Later</button>
    <dialog id=d><button id=c>Close</button></dialog><div id=n></div><script>
    o.onclick = () => d.showModal(); c.onclick = () => d.close();
    l.onclick = () => { n.innerHTML = '<button onclick="this.textContent = 1">New</button>'; };
    </script>"""
    controls = _browse(job, page, operate=True)[0]["controls"]
    mouse = {each["name"]: each["changed"] for each in controls if each["by"] == "mouse"}
    assert mouse.items() >= {"Open": True, "Later": True, "Close": True, "New": True}.items()


def test_what_a_page_asks_from_outside_is_named(job: Job) -> None:
    page = '<!doctype html><title>x</title><script src="https://cdn.example.com/chart.js"></script>'
    page += '<img alt="" src="near.png"><script>new Chart()</script>'
    for view, missing in (("preview", "http://localhost/near.png"), ("file", "/near.png")):
        visit = _browse(job, page, view)[0]
        found = {each["reason"]: each["url"] for each in visit["failed_requests"]}
        assert found["offline"] == "https://cdn.example.com/chart.js"
        assert found["missing"].endswith(missing)
        assert [each["text"] for each in visit["console"]] == ["Chart is not defined"]


def test_the_frame_keeps_the_page_without_an_origin(job: Job) -> None:
    page = """<!doctype html><title>x</title><script>
    try { localStorage.a = 1; } catch (error) { document.title = error.name; }</script>"""
    assert _browse(job, page)[0]["title"] == "SecurityError"
    assert _browse(job, page, "file")[0]["title"] == "x"


def test_libraries_are_put_into_the_page(job: Job) -> None:
    job.put(
        "page.html",
        """<!doctype html><title>x</title><canvas id=c></canvas><p id=f></p>
    <link rel="stylesheet" href="shelf/katex.css"><script defer src="shelf/katex.js"></script>
    <script src='shelf/chart.js'></script><script>
    katex.render('x^2', f);
    new Chart(c, {type: 'bar', data: {labels: ['a'], datasets: [{data: [1]}]}});
    document.fonts.load('16px KaTeX_Math').then(found => { document.title = found.length; });
    </script>""",
    )
    assert "shelf/chart.js  Chart.js 4" in job.shell("inline-libs")["stdout"]
    done = job.shell("inline-libs page.html")
    assert (done["exit_code"], done["stdout"]) == (
        0,
        "page.html: put in katex.js, chart.js, katex.css.\n",
    )
    visit = job.post(
        "browse", path="page.html", view="preview", policy=POLICY + "; font-src data:", frame=FRAME
    )["visits"][0]
    assert (visit["title"], visit["console"], visit["failed_requests"]) == ("1", [], [])
    job.put("other.html", '<script src="shelf/vue.js"></script><img src="https://a.example/b.png">')
    refused = job.shell("inline-libs other.html")
    assert refused["exit_code"] == 1
    assert "no vue.js on the shelf" in refused["stdout"] and "a.example/b.png" in refused["stdout"]


def test_a_page_that_loads_itself_again_is_still_tried_to_its_end(job: Job) -> None:
    page = """<!doctype html><title>x</title><label for=r>Size <output id=o>1</output></label>
    <input id=r type=range min=1 max=9 value=1 oninput="o.value = value">
    <button onclick="location.reload()">Start again</button>
    <button onclick="this.textContent += '!'">Last</button>"""
    controls = _browse(job, page, operate=True)[0]["controls"]
    names = [each["name"] for each in controls if each["by"] == "mouse"]
    assert sorted(names) == ["Last", "Size 1", "Start again"]
    assert all(each["changed"] for each in controls)


def test_what_moves_by_itself_is_not_put_down_to_a_control(job: Job) -> None:
    page = """<!doctype html><title>x</title><p id=clock></p><canvas id=c></canvas>
    <button>Dead</button> <button onclick="this.textContent = 'Done'">Live</button><script>
    setInterval(() => { clock.textContent = Date.now(); }, 700);
    let at = 0;
    (function draw() { c.getContext('2d').fillRect(at++ % 300, 0, 1, 90);
      requestAnimationFrame(draw); })();</script>"""
    controls = _browse(job, page, operate=True)[0]["controls"]
    assert {(each["name"], each["changed"]) for each in controls} == {
        ("Dead", False),
        ("Live", True),
    }


@pytest.mark.parametrize("act", ["for (;;);", "while (confirm('Again?'));"])
def test_a_control_that_never_lets_go_is_named(job: Job, act: str) -> None:
    page = f"""<!doctype html><title>x</title><p>Read me</p><button onclick="{act}">Run</button>
    <button>Other</button>"""
    visit = _browse(job, page, operate=True)[0]
    assert "Read me" in visit["text"]
    assert [(each["name"], each["error"]) for each in visit["controls"]] == [
        ("Run", "The page stopped answering.")
    ]
    assert visit["controls_left"] == [] and visit["controls_untried"] == ["Other"]


def test_a_control_whose_turn_never_came_is_not_called_unusable(job: Job) -> None:
    slow = "const end = Date.now() + 9000; while (Date.now() < end); this.textContent += '!'"
    page = "<!doctype html><title>x</title>" + "".join(
        f'<button onclick="{slow}">Slow {n}</button>' for n in range(5)
    )
    visit = _browse(job, page, operate=True)[0]
    assert visit["controls_left"] == [] and "Slow 4" in visit["controls_untried"], visit


def test_a_control_that_another_one_takes_away_is_tried_first_next_time(job: Job) -> None:
    page = """<!doctype html><title>x</title><button onclick="this.parentNode.remove()">Close
    </button><button onclick="document.title += 1">Count</button>"""
    page = page.replace("<button onclick", "<div><button onclick", 1) + "</div>"
    controls = _browse(job, page, operate=True)[0]["controls"]
    mouse = {each["name"]: each["changed"] for each in controls if each["by"] == "mouse"}
    assert mouse == {"Close": True, "Count": True}


@pytest.mark.parametrize("drawn", ["opacity: 0", "left: -9999px"])
def test_an_answer_with_a_drawn_tick_box_can_be_given(job: Job, drawn: str) -> None:
    page = f"""<!doctype html><title>x</title><style>label {{ position: relative; display: block;
    padding: 20px }} input {{ position: absolute; {drawn} }}
    span {{ position: absolute; inset: 0; background: #eee }}</style>
    <label><input type=radio name=a value=X><span>X</span></label>"""
    steps = [
        {"do": "check", "target": "[value=X]", "hidden": True},
        {"do": "expect_value", "target": "[value=X]", "value": "checked=true"},
    ]
    visit = _browse(job, page, steps=steps, operate=True)[0]
    assert [each["ok"] for each in visit["steps"]] == [True, True], visit["steps"]
    assert visit["controls_left"] == []
    assert {(each["name"], each["changed"]) for each in visit["controls"]} == {("X", True)}


def test_on_a_phone_a_control_is_touched(job: Job) -> None:
    page = """<!doctype html><title>x</title><button id=b>Tap</button><script>
    b.ontouchstart = () => { b.dataset.by = 'finger'; };</script>"""
    desktop, phone = _browse(job, page, operate=True, viewports=[DESKTOP, PHONE])
    assert {each["changed"] for each in desktop["controls"]} == {False}
    assert {each["changed"] for each in phone["controls"]} == {True}


def test_the_script_of_the_preview_runs_in_the_page_only(job: Job) -> None:
    job.put("page.html", "<!doctype html><title>x</title><p>x</p>")
    script = "if (window !== parent) addEventListener('load', () => { document.title += said; });"
    visit = job.post(
        "browse",
        path="page.html",
        view="preview",
        policy=POLICY,
        frame=FRAME,
        script=f"const said = '!'; {script}",
        viewports=[DESKTOP],
    )["visits"][0]
    assert (visit["title"], visit["console"]) == ("x!", [])


def test_many_pages_at_once_find_room_for_their_browsers(job: Job) -> None:
    job.put(
        "page.html",
        "<!doctype html><title>x</title><button onclick='a.textContent += 1'>Go"
        "</button><p id=a></p>",
    )
    with ThreadPoolExecutor(5) as pool:
        done = list(
            pool.map(lambda _: job.post("browse", path="page.html", operate=True), range(5))
        )
    assert [each["visits"][0]["title"] for each in done] == ["x"] * 5


BUSY = """<!doctype html><title>x</title><button id=b onclick="busy()">Go</button>
<button id=off disabled>Off</button><input id=i><input id=fixed readonly>
<button id=unseen style="visibility:hidden">Unseen</button><select id=s><option>one</select>
<div style="position:relative"><button id=under>Under</button>
<div style="position:absolute;inset:0;background:#fff">over it</div></div><script>
function busy() { setTimeout(() => {
  const end = Date.now() + 14000; while (Date.now() < end);
  b.insertAdjacentHTML('afterend', '<input id=late>'); }, 500); }
</script>"""


@pytest.mark.parametrize("late", ["fill", "expect_visible", "expect_text"])
def test_a_step_that_ran_out_of_time_is_no_finding_about_the_page(job: Job, late: str) -> None:
    steps = [
        {"do": "click", "target": "#b"},
        {"do": late, "target": "#late", "value": "x"},
        {"do": "reload"},
        {"do": "expect_visible", "target": "#b"},
    ]
    done = _browse(job, BUSY, steps=steps)[0]["steps"]
    assert [each["timed_out"] for each in done] == [False, True, False, False], done
    assert [each["ok"] for each in done] == [True, False, True, True], done


@pytest.mark.parametrize(
    "step",
    [
        {"do": "click", "target": "#off"},
        {"do": "click", "target": "#off", "hidden": True},
        {"do": "click", "target": "#unseen"},
        {"do": "click", "target": "#under"},
        {"do": "fill", "target": "#fixed", "value": "x", "hidden": True},
        {"do": "select", "target": "#s", "value": "two"},
        {"do": "fill", "target": "#not-there", "value": "x", "hidden": True},
        {"do": "expect_visible", "target": "#not-there"},
        {"do": "expect_value", "target": "#i", "value": "value=5"},
    ],
)
def test_what_is_seen_in_the_end_is_a_finding(job: Job, step: dict) -> None:
    [done] = _browse(job, BUSY, steps=[step])[0]["steps"]
    assert not done["ok"] and not done["timed_out"], done
