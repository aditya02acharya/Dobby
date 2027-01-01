// Pages as a model in a hurry writes them, and data that was never meant for a page.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { calc, type Stage, stage } from './stage.ts';

let show: Stage;
before(async () => { show = await stage(); });
after(() => show.end());

const open: Stage['open'] = (...page) => show.open(...page);

test('a language or a number of places that does not exist stops no page', async () => {
  const page = await open('<h1>It costs <output name="cost" data-places="two"></output></h1>',
    { lang: 'en_US', more: calc('return { cost: 1234 };') });
  assert.equal(await page.frame.locator('h1').innerText(), 'It costs 1,234');
  await page.end();
});

test('names that every object has are no values, sources or places', async () => {
  const page = await open(`<h1>One</h1><p id="shown" data-when="constructor">Two</p>
    <p>Three <output name="toString"></output></p><p><span data-c="valueOf">Four</span></p>
    <figure data-map="#list" data-ground="town"></figure><ol id="list" data-pick="one">
    <li data-place="a"><h3>A</h3><li data-place="constructor"><h3>B</h3></ol>`,
  { data: { sources: { c1: { says: 'x' } }, town: { half: 100, credit: 'Invented', places: { a: { at: [0, 0] } } } } });
  assert.equal(await page.frame.locator('#shown').isVisible(), false);
  assert.deepEqual(await page.faults(), [
    'map: constructor is not on record', 'data-when: nothing gives constructor',
    'output toString: no value', 'source valueOf: not on record',
  ]);
  await page.end();
});

test('a source without a date says nothing about one, and markup in it is text', async () => {
  const page = await open('<h1>One</h1><p><span data-c="c1">Two</span></p>',
    { data: { sources: { c1: { says: '</script><img src=x onerror=alert(1)>', who: 'A letter' } } } });
  await page.frame.locator('[data-c]').click();
  const slip = page.frame.getByRole('dialog');
  assert.match(await slip.innerText(), /^Rests on\s+<\/script><img src=x onerror=alert\(1\)>\s+A letter\s+Close$/);
  await page.end();
});

test('a row without its figure is left out whole, so that no cell moves under another heading', async () => {
  const page = await open(`<h1>One</h1><table><tr><th>Bank<th>Rate<th>Cost</tr>
    <tr><td>North<td><output name="rate"></output><td>500</tr><tr><td>South<td>3<td>400</tr></table>`);
  assert.equal(await page.frame.getByText('500').isVisible(), false);
  assert.equal(await page.frame.getByText('400').isVisible(), true);
  await page.end();
});

test('the derived words lose nothing that is seen, and say nothing that is hidden', async () => {
  const page = await open(`<h1>One</h1><p data-c="c1">A whole paragraph.</p>
    <ul><li>First<ul><li>Inner</ul><li data-c="c1"><h3>Second</h3><p>With words</p></ul>
    <div>Between <b>blocks</b><p>Then</p><article><h4>Small</h4>End</article></div>
    <table><caption>Rates</caption><tr><th>Bank<th>Rate</tr><tr data-when="late"><td>Gone<td>9</tr>
    <tr><td colspan="2">Both</tr></table>
    <label><input type="checkbox" name="milk"> Milk</label> <label><input type="checkbox" name="eggs"> Eggs</label>
    <p>From <input type="date" name="day" value="2027-01-02" aria-label="Day"></p>`,
  { data: { sources: { c1: { says: 'x', who: 'y' } } }, more: calc('return { late: false };') });
  assert.equal(await page.markdown(), `# One

A whole paragraph.[^c1]

- First
   - Inner
- **Second**. With words[^c1]

Between **blocks**

Then

#### Small

End

Rates

| Bank | Rate |
| --- | --- |
| Both |  |

- Milk
- Eggs

From 2027-01-02`);
  await page.end();
});

test('a copied text has what stands in its fields, and no numbers of sources', async () => {
  const page = await open(`<h1>One</h1><div id="letter"><p>Dear <input name="who" value="Ada" aria-label="Who">,<br>
    on <select name="day" aria-label="Day"><option>Monday<option>Tuesday</select> <span data-c="c1">we leave</span>.</p></div>
    <button data-copy="#letter">Copy</button><button data-copy="#gone">Copy nothing</button><textarea aria-label="Paste"></textarea>`,
  { data: { sources: { c1: { says: 'x', who: 'y' } } } });
  await page.frame.locator('select').selectOption('Tuesday');
  await page.frame.getByText('Copy', { exact: true }).click();
  await page.frame.locator('textarea').focus();
  await page.page.keyboard.press('Control+V');
  assert.equal(await page.frame.locator('textarea').inputValue(), 'Dear Ada,\non Tuesday we leave.');
  assert.equal(await page.frame.locator('#letter').count(), 1);
  assert.deepEqual(await page.faults(), ['data-copy: data-copy speaks of #gone, which is not here']);
  await page.end();
});

test('a figure beyond the limits of its field is not counted with, and does not stay there', async () => {
  const page = await open(`<h1>It costs <output name="cost"></output></h1>
    <input type="number" name="guests" min="1" max="100" value="5" aria-label="Guests">`,
  { more: calc('return { cost: now.guests ? now.guests * 10 : "?" };') });
  await page.frame.locator('input').fill('99999');
  assert.equal(await page.frame.locator('h1').innerText(), 'It costs ?');
  await page.page.keyboard.press('Tab');
  assert.equal(await page.frame.locator('h1').innerText(), 'It costs 1,000');
  assert.equal(await page.frame.locator('input').inputValue(), '100');
  await page.page.keyboard.press('Shift+Tab');
  await page.page.keyboard.press('Backspace');
  await page.page.keyboard.press('Tab');
  assert.equal(await page.frame.locator('input').inputValue(), '');
  await page.end();
});

test('an axis of small figures and of years is written as it is', async () => {
  const page = await open(`<h1>One</h1><figure data-chart="across" data-x="year" data-y="gap" data-unit="€" data-plain>
    <input type="range" name="year" min="2021" max="2031" step="2" value="2023" aria-label="Year"></figure>`,
  { more: calc('return { gap: (now.year - 2026.5) / 10 };') });
  const words = await page.frame.locator('figure svg text').allTextContents();
  assert.ok(['−€0.50', '€0.25', '2022', '−€0.35', '2025 – 2027: here it turns'].every((each) => words.includes(each)), words.join());
  const box = await page.frame.locator('figure svg').boundingBox();
  assert.ok(box);
  for (const [share, year] of [[0.5, '2025'], [0.99, '2031']] as const) {
    await page.page.mouse.click(box.x + box.width * share, box.y + 100);
    assert.equal(await page.frame.locator('input').inputValue(), year);
    assert.equal(await page.frame.evaluate(() => String(window.dobby.now.year)), year);
  }
  await page.end();
});

test('a chart asks only for values that its field can have, and names no other', async () => {
  const chart = (step: string, turn: number, width: number) => open(`<h1>One</h1>
    <figure data-chart="across" data-x="n" data-y="gap" data-title="Gain" data-xunit=" m">
    <input type="range" name="n" min="0" max="1000" step="${step}" value="0" aria-label="N"></figure>`,
  { width, more: `<script>window.asked = new Set();</script>${calc(`asked.add(now.n); return { gap: now.n - ${turn} };`)}` });
  for (const [step, turn, width, said, most] of [
    ['100', 430, 1280, '400 – 500 m: here it turns', 11], ['100', 500, 1280, '500 m: no difference', 11],
    ['1', 630.5, 1280, '630 – 631 m: here it turns', 420], ['1', 630.5, 390, '630 – 631 m', 420],
  ] as const) {
    const page = await chart(step, turn, width);
    const words = await page.frame.locator('figure svg text').allTextContents();
    assert.ok(words.includes(said), `${said}: ${words.join()}`);
    const asked = await page.frame.evaluate(() => [...(window as unknown as { asked: Set<number> }).asked]);
    assert.deepEqual(asked.filter((n) => n % Number(step)), []);
    assert.ok(asked.includes(1000) && asked.length <= most, String(asked.length));
    const coloured = await page.frame.locator('figure svg').evaluate((svg) => {
      const [x, y] = ['cx', 'cy'].map((name) => Number(svg.querySelector('circle')?.getAttribute(name))) as [number, number];
      return [-5, 5].flatMap((beside) => [...svg.querySelectorAll<SVGPathElement>('path[fill^=var]')].map((side) =>
        side.isPointInFill(new DOMPoint(x + beside, y - 0.5)) || side.isPointInFill(new DOMPoint(x + beside, y + 0.5))));
    });
    assert.deepEqual(coloured, [false, true, true, false], 'better and worse before it turns, and after');
    await page.end();
  }
});

test('a figure that no step leads to is not counted with, typed or from the address', async () => {
  const field = '<input type="number" name="n" min="0" max="100" step="5" value="50" aria-label="N">';
  const page = await open(`<h1>It is <output name="twice"></output></h1>${field}`, { more: calc('return { twice: now.n === null ? "?" : 2 * now.n };') });
  const n = page.frame.locator('input');
  await n.focus();
  for (const [key, shows, counts] of [['3', '3', '?'], ['5', '35', 70], ['7', '357', '?']] as const) {
    if (key === '3') await n.press('ControlOrMeta+a');
    await n.press(key);
    assert.deepEqual([await n.inputValue(), await page.frame.locator('h1').innerText()], [shows, `It is ${counts}`]);
  }
  await n.fill('38');
  await n.press('Tab');
  assert.deepEqual([await n.inputValue(), await page.frame.locator('h1').innerText()], ['40', 'It is 80']);
  await n.fill('999');
  await n.press('Tab');
  assert.equal(await n.inputValue(), '100');
  await page.end();

  show.write('kept', `<!doctype html><html lang="en"><meta charset="utf-8"><title>Kept</title>
    <link rel="stylesheet" href="shelf/dobby.css"><script src="shelf/dobby.js"></script><main><h1>Kept</h1>${field}
    <input type="range" name="far" min="0.1" max="0.8" step="0.1" value="0.1" aria-label="Far">
    <input type="checkbox" name="tax" aria-label="Tax"><select name="town" aria-label="Town"><option>Bern<option>Genf</select>
    <input type="radio" name="way" value="bus" checked aria-label="Bus"><input name="who" value="Ada" aria-label="Who"></main></html>`);
  const { page: disk } = await show.fromDisk('kept');
  const kept = async (values: Record<string, unknown>) => {
    await disk.goto(`${disk.url().split('#')[0]}#${encodeURIComponent(JSON.stringify(values))}`);
    await disk.reload();
    return disk.evaluate(() => ({ ...window.dobby.values() }));
  };
  const first = { n: 50, far: 0.1, tax: false, town: 'Bern', way: 'bus', who: 'Ada' };
  assert.deepEqual(await kept({ n: 38, far: 9, tax: true, town: 'Genf', who: 'Bo', place: 'oak' }),
    { ...first, n: 40, far: 0.8, tax: true, town: 'Genf', who: 'Bo', place: 'oak' });
  assert.deepEqual(await kept({ n: '38', far: null, tax: 'yes', town: 'Rome', way: 'tram', who: 5 }), first);
  await disk.context().close();
});

test('a drawing that is given no number is named and left out, now and after a change', async () => {
  const page = await open(`<h1>One</h1><figure id="chart"></figure>
    <input type="range" name="late" min="0" max="1" value="0" aria-label="Late">`, { more: `<script>
      const chart = dobby.plot(document.getElementById('chart'), () => ({ label: 'Rain', x: [0, 1], y: [0, 1],
        lines: [{ points: [[0, 0], [1, dobby.values().late ? NaN : 1]] }] }));
      dobby.on(chart.again);</script>` });
  const chart = page.frame.locator('figure svg');
  assert.equal(await chart.isVisible(), true);
  await page.frame.locator('input').fill('1');
  assert.equal(await chart.isVisible(), false);
  assert.deepEqual(await page.faults(), ['drawing “Rain”: “d” of a path is no number']);
  await page.end();
});

test('things with a plain or a long name, chosen with the keys', async () => {
  const page = await open(`<h1>One</h1><figure data-links="#list"></figure>
    <ol class="dobby-places" id="list" data-pick="link"><li data-link="ada bo"><h3>Ada and Bo</h3><li data-link="ada cy"><h3>Ada and Cy</h3></ol>
    <figure data-links="#none"></figure><ol id="none" data-pick="other"></ol>`,
  { data: { data: { things: { ada: 'Ada', bo: ['Bartholomäus Featherstonehaugh-Cholmondeley', 'born in 1899'], cy: ['北京市朝阳区人民公园东门的朋友', 'writes until 1919'] } } } });
  assert.equal(await page.frame.locator('figure').count(), 1);
  assert.equal(await page.frame.locator('.dobby-links-name').first().textContent(), 'Ada');
  assert.equal(await page.frame.locator('.dobby-links-more').last().textContent(), 'writes until 1919');
  const tooWide = await page.frame.evaluate(() => [...document.querySelectorAll<SVGTextElement>('.dobby-links-name')]
    .filter((name) => name.getBBox().width > 150).map((name) => name.textContent));
  assert.deepEqual(tooWide, []);
  assert.match(await page.frame.locator('.dobby-links-name title').first().innerHTML(), /^Bartholomäus Featherstonehaugh-Cholmondeley$/);
  await page.frame.locator('li').nth(1).focus();
  await page.page.keyboard.press('Enter');
  assert.equal(await page.frame.locator('li[aria-current]').innerText(), '2\nAda and Cy');
  assert.equal(await page.frame.evaluate(() => window.dobby.values().link), '2');
  await page.end();
});

test('two maps on one page: each has its own choice, or one list with one set of numbers', async () => {
  const figure = (list: string) => `<figure data-map="#${list}" data-ground="town"></figure>`;
  const list = (id: string) => `<ol class="dobby-places" id="${id}" data-pick="${id}one">
    <li data-place="a"><h3>人民公园</h3><li data-place="b"><h3>المكتبة</h3></ol>`;
  const page = await open(`<h1>One</h1>${figure('x')}${figure('x')}${list('x')}${figure('y')}${list('y')}`,
    { data: { town: { half: 100, credit: 'Invented', places: { a: { at: [0, 0] }, b: { at: [50, 20] } } } } });
  assert.deepEqual(await page.faults(), []);
  assert.deepEqual(await page.frame.locator('#x .dobby-no').allTextContents(), ['1', '2']);
  await page.frame.locator('#x li').first().click();
  await page.frame.locator('#y li').last().click();
  assert.deepEqual(await page.frame.locator('.dobby-map-mark.dobby-on text').allTextContents(), ['1', '1', '2']);
  await page.end();
});

test('5,000 rows and 5,000 places answer in time', async () => {
  const ids = Array.from({ length: 5000 }, (_, index) => `p${index}`);
  const places = Object.fromEntries(ids.map((id, index) => [id, { at: [((index * 37) % 760) - 380, ((index * 91) % 760) - 380] }]));
  const page = await open(`<h1>One</h1><figure data-map="#list" data-ground="town"></figure>
    <ol class="dobby-places" id="list" data-pick="one">${ids.map((id) => `<li data-place="${id}"><h3>${id}</h3>`).join('')}</ol>
    <table>${ids.map((id) => `<tr><td>${id}<td>1</tr>`).join('')}</table>`,
  { data: { town: { half: 400, credit: 'Invented', places } } });
  const took = await page.frame.evaluate(() => {
    const start = performance.now();
    window.dobby.set({ one: 'p9' });
    window.dobby.markdown();
    return performance.now() - start;
  });
  assert.ok(took < 5000, `${took} ms`);
  await page.end();
});

for (const name of ['loan', 'places', 'arabic', 'family', 'own']) {
  test(`${name}: at 200 % on a small screen nothing runs out to the side`, async () => {
    for (const width of [640, 320]) {
      const { page, frame } = await show.framed(name, { viewport: { width, height: 450 } });
      const tooWide = await frame.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      assert.ok(tooWide <= 0, `${name} at ${width}: ${tooWide}px too wide`);
      await page.context().close();
    }
  });
}
