// What a look at a page finds, and what the shelf does so that there is nothing to find.
import assert from 'node:assert/strict';
import { after, before, test } from 'node:test';
import { calc, type Stage, stage } from './stage.ts';

let show: Stage;
before(async () => { show = await stage(); });
after(() => show.end());

const PHONE = 390;
const CARD = '<div style="border:1mm solid;height:44mm"><b style="font-size:20pt">Card</b></div>';
const board = (cards: number) =>
  `<h1>Board</h1><div id="board" style="display:grid;grid-template-columns:repeat(3,1fr);gap:4mm">${CARD.repeat(cards)}</div>`;
const drawn = (inside: string, more = '') =>
  `<h1>One</h1><svg viewBox="0 0 300 100" role="img" aria-label="A drawing" ${more}>${inside}</svg>`;

const TOWN = {
  half: 720, credit: 'Invented',
  street: [[[-720, 100], [720, 100]]],
  places: {
    farm: { at: [-690, 160], walk: [[0, 0], [-690, 160]] },
    yard: { at: [600, 170], walk: [[0, 0], [600, 170]] },
  },
};
const map = (figure = 'data-from="Home"', around = '') => `<h1>One</h1><div style="${around}">
  <figure data-map="#list" data-ground="town" ${figure}></figure></div>
  <ol class="dobby-places" id="list" data-pick="one"><li data-place="yard"><h3>The yard</h3><li data-place="farm"><h3>The farm</h3></ol>`;
const chosen = calc('return { one: "yard" };');

test('a chart has nothing to mend at any of its values, at any width', async () => {
  const chart = `<h1>One</h1><figure data-chart="across" data-x="n" data-y="gain" data-unit="€" data-title="Gain"
    data-up="Better than 60" data-down="Worse than 60"><input type="range" name="n" min="20" max="80" step="1" value="48" aria-label="N"></figure>
    <input type="range" name="cost" min="0" max="4" step="1" value="0" aria-label="Cost">`;
  for (const width of [1440, 700, PHONE]) {
    const page = await show.open(chart, { width, more: calc('return { gain: 12 - (now.n - 48) ** 2 / 12 - now.cost * (now.n - 60) };') });
    const names = new Set<string>();
    for (let cost = 0; cost <= 4; cost += 1) {
      for (let n = 20; n <= 80; n += 4) {
        await page.frame.evaluate((to) => window.dobby.set(to), { n, cost });
        assert.deepEqual(await page.faults(), [], `n ${n}, cost ${cost}, ${width} wide`);
        for (const words of await page.frame.locator('figure svg').allTextContents()) names.add(words.includes('Worse') ? 'worse' : '');
      }
    }
    assert.ok(names.has('worse') || width === PHONE, 'a phone may have no room for it');
    await page.end();
  }
});

test('a list has its numbers or dots, and one with numbers of its own has no others', async () => {
  const page = await show.open(`<h1>One</h1><ul id="dots"><li>First<li>Second</ul><ol id="numbers"><li>First<li>Second</ol>
    ${map()}`, { data: { town: TOWN }, more: chosen });
  const look = (list: string) => page.frame.locator(`${list} > li`).last().evaluate((item) => {
    const [own, before] = [item.getBoundingClientRect(), item.previousElementSibling?.getBoundingClientRect()];
    const { listStyleType } = getComputedStyle(item);
    return { listStyleType, inwards: own.left - (item.parentElement?.getBoundingClientRect().left ?? 0), apart: own.top - (before?.bottom ?? 0) };
  });
  const [dots, numbers, places] = [await look('#dots'), await look('#numbers'), await look('#list')];
  assert.deepEqual([dots.listStyleType, numbers.listStyleType, places.listStyleType], ['disc', 'decimal', 'none']);
  for (const { inwards, apart } of [dots, numbers]) assert.ok(inwards > 20 && apart > 3, `${inwards}, ${apart}`);
  assert.equal(places.inwards, 0);
  await page.end();
});

test('a map on a phone holds every goal, names its start and says that it shows one way of several', async () => {
  const page = await show.open(map(), { data: { town: TOWN }, more: chosen, width: PHONE });
  const { frame } = page;
  assert.deepEqual(await page.faults(), []);
  for (const mark of await frame.locator('.dobby-map-mark circle:not(.dobby-map-finger), .dobby-map-start circle').all()) {
    const box = await mark.boundingBox();
    assert.ok(box && box.x >= 0 && box.x + box.width <= PHONE, JSON.stringify(box));
  }
  // The record has no place `from`, but its ways begin somewhere.
  assert.equal(await frame.locator('.dobby-map-start').count(), 1);
  assert.ok((await frame.locator('figure svg text').allTextContents()).includes('Home'));
  const says = frame.locator('.dobby-map-says');
  assert.equal(await says.innerText(), 'Only the way to 1 is drawn. Press another place to see its way.');
  await frame.locator('#list li').last().click();
  assert.match(await says.innerText(), /^Only the way to 2/);
  await frame.getByRole('button', { name: 'Closer' }).click();
  assert.match(await says.innerText(), /Not in this view: 1$/);
  assert.deepEqual(await page.faults(), []); // it says so itself
  await page.end();
});

test('on a small map nothing hides a goal or is cut off', async () => {
  const long = 'Bäckerei am Alten Markt gegenüber dem Rathaus';
  const places = {
    from: { at: [0, 0] }, north: { at: [-3900, 3900] }, east: { at: [3900, 3900] },
    around: { at: [3700, 200], about: 10 }, near: { at: [3300, 200] }, south: { at: [-3900, -3900] },
  };
  const list = Object.keys(places).slice(1).map((id) => `<li data-place="${id}"><h3>${long}</h3>`).join('');
  const page = await show.open(`<h1>One</h1><figure data-map="#list" data-ground="town" data-from="Home"></figure>
    <ol class="dobby-places" id="list" data-pick="one">${list}</ol>`, {
    data: { town: { half: 4000, credit: 'Invented by somebody', places } },
    more: calc('return { one: "around" };'), lang: 'de', width: 320,
  });
  const { cut, hidden } = await page.frame.evaluate(() => {
    const map = (document.querySelector('figure svg') as SVGElement).getBoundingClientRect();
    const words = [...document.querySelectorAll<SVGElement>('figure svg text')];
    for (const each of words) each.style.pointerEvents = 'auto';
    return {
      cut: words.filter((each) => {
        const { left, right } = each.getBoundingClientRect();
        return left < map.left || right > map.right;
      }).map(({ textContent }) => textContent),
      hidden: [...document.querySelectorAll('.dobby-map-mark')].filter((mark) => {
        const { left, top, width, height } = (mark.querySelector('text') as SVGElement).getBoundingClientRect();
        return !mark.contains(document.elementFromPoint(left + width / 2, top + height / 2));
      }).map(({ textContent }) => textContent),
    };
  });
  assert.deepEqual({ cut, hidden }, { cut: [], hidden: [] });
  assert.ok((await page.frame.locator('figure svg text').allTextContents()).includes('2000 m'));
  await page.end();
});

test('a map whose ways begin nowhere, and one whose goals are cut off, are faults', async () => {
  const nameless = await show.open(map(''), { data: { town: TOWN }, more: chosen });
  assert.deepEqual(await nameless.faults(), ['map: nothing says where its ways begin. Name the place in data-from']);
  await nameless.end();
  const cut = await show.open(map(undefined, 'width:300px;overflow:hidden'), {
    data: { town: TOWN }, more: `${chosen}<style>figure{width:600px}</style>` });
  assert.deepEqual(await cut.faults(), [
    'map: the start, 1 lie outside of its frame. Give the map more room, or take the place out of the list']);
  await cut.end();
});

test('on a phone a sheet of text flows, though it is written as whole', async () => {
  const page = await show.open(`<h1>Rules</h1><p>Agree first how the votes are counted.</p>
    <table><tr><th>Way<th>Winner</tr><tr><td>Points<td>The tern</tr></table><ol><li>Agree.<li>Vote.</ol>`,
  { as: 'class="dobby-paper dobby-whole"', width: PHONE });
  assert.equal(await page.frame.locator('main').evaluate((main) => getComputedStyle(main).zoom), '1');
  const size = await page.frame.locator('p').first().evaluate((words) => words.getBoundingClientRect().height);
  assert.ok(size > 20, `${size}px for a line`);
  assert.equal(await page.frame.getByRole('button', { name: 'Closer' }).count(), 0);
  assert.deepEqual(await page.faults(), []);
  await page.end();
});

test('a sheet with a layout keeps it on a phone, and comes closer by a finger and by a key', async () => {
  const page = await show.open(board(6), { as: 'class="dobby-paper dobby-whole"', width: PHONE });
  const { frame } = page;
  const wide = async () => (await frame.locator('main').boundingBox())?.width ?? 0;
  const tooWide = () => frame.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  assert.ok(await wide() < PHONE && await tooWide() <= 0);
  assert.deepEqual(await page.faults(), []);

  const last = frame.locator('#board > div').nth(5);
  const before = await last.boundingBox();
  assert.ok(before);
  const [x, y] = [before.x + before.width / 2, before.y + before.height / 2];
  await page.page.mouse.click(x, y);
  assert.ok(await wide() > 790);
  assert.ok(await tooWide() <= 0, 'a phone zooms out where the window itself is wider');
  const now = await last.boundingBox();
  assert.ok(now && now.x < x && now.x + now.width > x && now.y < y && now.y + now.height > y, 'it is still under the finger');
  assert.ok(await frame.getByRole('button', { name: 'All of it' }).isVisible());
  await page.page.setViewportSize({ width: PHONE, height: 840 }); // the bars of the browser come back
  await frame.waitForFunction(() => innerHeight === 840);
  assert.deepEqual(await last.boundingBox(), now);

  await frame.getByRole('button', { name: 'All of it' }).focus();
  await page.page.keyboard.press('Enter');
  assert.ok(await wide() < PHONE && await tooWide() <= 0);
  await page.page.keyboard.press('Enter');
  assert.ok(await wide() > 790);
  await page.end();
});

test('a sheet keeps its layout on a phone if it has one on paper, however late it comes', async () => {
  const box = (display: string) => `<div style="${display};border:1mm solid;width:52mm;height:40mm">Table</div>`;
  const picture = encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="800"/>');
  for (const [main, more] of [
    [box('display:inline-block').repeat(6), ''],
    [`<div style="display:flex;flex-wrap:wrap">${box('').repeat(6)}</div>`, ''],
    [`<img alt="A plan" src="data:image/svg+xml,${picture}">`, ''],
    ['<div id="late" style="display:grid;grid-template-columns:1fr 1fr"></div>',
      `<script>addEventListener('DOMContentLoaded', () => { document.querySelector('#late').innerHTML = '${box('').repeat(2)}'; });</script>`],
  ] as const) {
    const page = await show.open(`<h1>Seats</h1>${main}`, { more, as: 'class="dobby-paper dobby-whole"', width: PHONE });
    // By itself on a phone, the window grows as soon as something is wider than it.
    const { page: alone } = await show.fromDisk('made', { viewport: { width: PHONE, height: 900 }, isMobile: true });
    for (const where of [page.frame, alone]) {
      assert.equal(await where.locator('main.dobby-kept').count(), 1, main);
      assert.ok(await where.evaluate(() => document.documentElement.scrollWidth <= innerWidth), main);
    }
    await alone.context().close();
    await page.end();
  }
});

test('a picture is never wider than the page', async () => {
  const picture = encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="800"/>');
  const page = await show.open(`<h1>One</h1><img alt="A" width="1200" height="800" src="data:image/svg+xml,${picture}">`, { width: PHONE });
  const box = await page.frame.locator('img').boundingBox();
  assert.ok(box && box.width <= PHONE && Math.abs(box.width / box.height - 1.5) < 0.02, JSON.stringify(box));
  await page.end();
});

test('a list is copied and handed on with the numbers that a reader sees', async () => {
  const page = await show.open(`<h1>One</h1><div id="words"><ol start="4"><li>Four<li hidden>Gone<li value="9">Nine<li>Ten</ol>
    <ol reversed><li>Two<li>One</ol><ul><li>Dot</ul><ol style="list-style:none"><li>Bare</ol></div>
    <button data-copy="#words">Copy</button><textarea></textarea>`);
  assert.match(await page.markdown(), /4\. Four\n9\. Nine\n10\. Ten\n\n2\. Two\n1\. One\n\n- Dot/);
  await page.frame.getByRole('button', { name: 'Copy' }).click();
  await page.frame.locator('textarea').focus();
  await page.page.keyboard.press('Control+V');
  assert.deepEqual((await page.frame.locator('textarea').inputValue()).split(/\n+/),
    ['4. Four', '9. Nine', '10. Ten', '2. Two', '1. One', '- Dot', 'Bare']);
  await page.end();
});

test('a sheet prints the same, from a phone and from a wide window', async () => {
  const boxes: unknown[] = [];
  for (const width of [PHONE, 1280]) {
    const page = await show.open(board(6), { as: 'class="dobby-paper dobby-whole"', width });
    await page.end();
    const { page: alone } = await show.fromDisk('made', { viewport: { width, height: 900 } });
    await alone.emulateMedia({ media: 'print' });
    await alone.setViewportSize({ width: 688, height: 1000 });
    assert.equal(await alone.locator('.dobby-nearer').isVisible(), false);
    boxes.push(await alone.locator('#board > div').last().boundingBox());
    await alone.context().close();
  }
  assert.ok(boxes[0]);
  assert.deepEqual(boxes[0], boxes[1]);
});

test('words that are too small on a phone are named, and only there', async () => {
  const small = '<svg viewBox="0 0 900 90" role="img" aria-label="Wide"><text x="9" y="40">Berta</text></svg>';
  const main = `<h1>One</h1><p style="font-size:9px">Not before noon</p>${small}<p>Fine</p>`;
  const phone = await show.open(main, { width: PHONE });
  const [fault, ...others] = await phone.faults();
  assert.match(fault ?? '', /^phone: words under 11 px, the smallest 5\.\d: “Berta”, “Not before noon”\. Write larger/);
  assert.deepEqual(others, []);
  await phone.end();
  const wide = await show.open(main);
  assert.deepEqual(await wide.faults(), []);
  await wide.end();
});

test('a line through a word is a fault; one below it, beside it, or covered is none', async () => {
  const word = '<text x="50" y="50">THE KROLLS</text>';
  const line = (d: string) => `<path d="${d}" stroke="black" fill="none"/>`;
  const cover = '<rect x="40" y="30" width="110" height="30" fill="white"/>';
  const through = 'M70 0V100';
  const fine = [
    line('M50 54H130') + word, // under the word
    line('M20 0V100H200') + word, // around it
    line(through) + cover + word,
    line(through) + word.replace('<text', '<text class="dobby-halo"'),
    `<path d="${through}" stroke="transparent" fill="none"/>${word}`,
    `<path d="M0 45H300" stroke="silver" stroke-width="24"/>${word}`, // a bar with its name on it
    `<g stroke-width="0">${line(through)}</g><path d="${through}" stroke="black" stroke-opacity="0"/>${word}`,
    // a curve beyond the axes of a chart, where the drawing cuts it off
    `<defs><clipPath id="axes"><rect x="160" y="0" width="140" height="100"/></clipPath></defs>
      <g clip-path="url(#axes)">${line('M0 45H300')}</g>${word}`,
  ];
  for (const inside of fine) {
    const page = await show.open(drawn(inside));
    assert.deepEqual(await page.faults(), [], inside);
    await page.end();
  }
  const fault = 'drawing: a line runs through “THE KROLLS”. Lead it around the word, or move the word';
  const turned = `<g transform="rotate(20 60 50) scale(1.5)">${word}${line('M30 45H140')}</g>`;
  for (const inside of [line(through) + word, cover + line(through) + word, turned]) {
    const page = await show.open(drawn(inside));
    assert.deepEqual(await page.faults(), [fault], inside);
    await page.end();
  }
});

test('a line through a word is found in time where a drawing has much in it', async () => {
  const zigzag = (count: number, step: number) => `<path stroke="black" fill="none" d="M${Array.from({ length: count },
    (_, index) => `${(index * step) % 300} ${index % 2 ? 0 : 50}`).join('L')}"/>`;
  const towns = Array.from({ length: 80 }, (_, index) =>
    `<text x="${(index % 10) * 30}" y="${80 + index}">T${index}</text>`).join('');
  const times = (count: number, make: (index: number) => string) => Array.from({ length: count }, (_, index) => make(index)).join('');
  const nodes = times(400, (index) => `<path stroke="black" d="M0 ${index % 90}L300 ${index % 70}"/>`) +
    times(400, (index) => `<circle cx="${(index % 25) * 12}" cy="${Math.floor(index / 25) * 6}" r="9" fill="white"/>`) +
    times(200, (index) => `<text x="${(index % 20) * 12 + 6}" y="${Math.floor(index / 20) * 8 + 9}" font-size="6">N</text>`);
  for (const [inside, struck] of [[zigzag(40_000, 0.0074) + towns, 0], [zigzag(3000, 0.1) + '<text x="50" y="32">Lost</text>', 1], [nodes, 0]] as const) {
    const page = await show.open(drawn(inside));
    const began = Date.now();
    assert.equal((await page.faults()).length, struck);
    assert.ok(Date.now() - began < 20_000, `${Date.now() - began} ms`);
    await page.end();
  }
});

test('a drawing in a font of the reader’s machine is a fault, inside of a picture too', async () => {
  const own = await show.open(drawn('<text x="9" y="50" font-family="Arial">Solveig</text>'));
  assert.deepEqual(await own.faults(), []); // the page gives it its own
  await own.end();
  const foreign = await show.open(drawn('<text x="9" y="50" style="font-family:Arial,sans-serif">Solveig</text>'));
  assert.match((await foreign.faults()).join('|'), /^drawing: its words are set in “arial”, a font of the reader's machine\. [^|]*$/);
  await foreign.end();
  const picture = (inside: string) => {
    const source = `<svg xmlns="http://www.w3.org/2000/svg" width="90" height="40">${inside}</svg>`;
    // The first is written as models write it, with a bare per cent sign.
    return [`data:image/svg+xml;utf8,${source.replaceAll('"', "'").replace("width='90'", "width='100%'")}`,
      `data:image/svg+xml;base64,${Buffer.from(source).toString('base64')}`, `data:image/svg+xml,${encodeURIComponent(source)}`]
      .map((src) => `<h1>One</h1><img alt="A boat" src="${src}">`);
  };
  for (const [inside, faults] of [['<text y="20">N 41 V</text>', 1], ['<path d="M0 0H9"/>', 0]] as const) {
    for (const main of picture(inside)) {
      const page = await show.open(main);
      assert.equal((await page.faults()).filter((each) => /a picture has words in a font/.test(each)).length, faults);
      await page.end();
    }
  }
  const saved = await show.open(drawn('<text x="9" y="50">Solveig</text>'));
  await saved.frame.evaluate(() => window.dobby.photograph(document.querySelector('svg') as SVGElement, 90, 40));
  assert.match((await saved.faults()).join('|'), /a picture has words in a font/);
  await saved.end();
});

test('what lands alone on another printed page is a fault, as the printer has it', async () => {
  const text = (lines: number) => `<h1>Rules</h1>${'<p>One rule of the club.</p>'.repeat(lines)}<p>The last word</p>`;
  const cases = [
    [board(12), 'class="dobby-paper dobby-whole"', 1, null],
    [board(21), 'class="dobby-paper dobby-whole"', 2, /^print: sheet 1 needs 2 pages, and “Card” would stand alone on the last\. .*two sheets$/],
    [text(20), 'class="dobby-paper"', 1, null],
    [text(32), 'class="dobby-paper"', 2, /^print: sheet 1 needs 2 pages, and .*“The last word”.* would stand alone on the last/],
    [text(45), 'class="dobby-paper"', 2, null], // a second page with enough on it
  ] as const;
  const tall = '<div class="tall">For the screen</div>';
  const styled = (rule: string, main: string) => `<style>${rule}</style>${main}`;
  const more = [
    // what holds in print and what does not, wherever it is written
    [styled('.tall{height:260mm;@media print{display:none}}', tall), 'class="dobby-paper dobby-whole"', 1, null],
    [styled('.tall{height:260mm}@media not screen{.tall{display:none}}', tall), 'class="dobby-paper dobby-whole"', 1, null],
    [`<style media="print">.tall{display:none!important}</style>${styled('.tall{height:270mm}', tall)}`, 'class="dobby-paper dobby-whole"', 1, null],
    [styled('@media (min-width:900px){.tall{height:270mm}}', tall), 'class="dobby-paper dobby-whole"', 1, null],
    [styled('@media (max-width:900px){.tall{height:270mm}}', tall), 'class="dobby-paper dobby-whole"', 2, /^print: sheet 1 needs 2 pages/],
    // a page that somebody began on purpose
    [`<h1>One</h1><p>Few</p><h2 style="page-break-before:always">Two</h2><p>Words</p>`, 'class="dobby-paper dobby-whole"', 2, /“Two”, “Words” would stand alone/],
    [`<h1>One</h1><p>Few</p><h2 style="page-break-before:always">Answers</h2><p>Words</p>`, 'class="dobby-paper"', 2, null],
    // another kind of paper
    [styled('@page{size:letter}.tall{height:255mm}', tall), 'class="dobby-paper dobby-whole"', 2, /^print: sheet 1 needs 2 pages/],
    [styled('@page{size:A5}.tall{height:200mm}', tall), 'class="dobby-paper dobby-whole"', 2, /^print: sheet 1 needs 2 pages/],
  ] as const;
  for (const [main, as, pages, fault] of [...cases, ...more]) {
    const page = await show.open(main, { as });
    const before = await page.frame.evaluate(() => document.documentElement.outerHTML.length);
    const faults = await page.faults();
    if (fault) assert.match(faults.join('|'), fault);
    else assert.deepEqual(faults, []);
    assert.equal(await page.frame.evaluate(() => document.documentElement.outerHTML.length), before, 'the page is as it was');
    await page.end();
    const { page: alone } = await show.fromDisk('made');
    const paper = (await alone.pdf({ preferCSSPageSize: true, format: 'A4' })).toString('latin1');
    assert.equal(paper.match(/\/Type\s*\/Page\b/g)?.length, pages, `${as} ${main.length}`);
    await alone.context().close();
  }
});

test('more things than one drawing can hold are a fault, and a group for each drawing is the way out', async () => {
  const ids = Array.from({ length: 30 }, (_, index) => `t${index}`);
  const things = Object.fromEntries(ids.map((id) => [id, id.toUpperCase()]));
  const list = (name: string, of: string[]) => `<figure data-links="#${name}"></figure>
    <ol class="dobby-places" id="${name}" data-pick="${name}one">${of.slice(1).map((id, index) =>
      `<li data-link="${of[Math.floor(index / 3)]} ${id}"><h3>${id}</h3>`).join('')}</ol>`;
  const one = await show.open(`<h1>One</h1>${list('all', ids)}`, { data: { data: { things } } });
  assert.deepEqual(await one.faults(), ['data-links: 30 things are too many for one drawing, because their lines cross. ' +
    'Make a figure and a list for each group of up to 25, or leave the figure out: the list says it in words']);
  assert.equal(await one.frame.locator('figure').count(), 0);
  assert.equal(await one.frame.locator('#all li').first().isVisible(), true);
  await one.end();
  const two = await show.open(`<h1>One</h1>${list('left', ids.slice(0, 15))}${list('right', ids.slice(15))}`, { data: { data: { things } } });
  assert.deepEqual(await two.faults(), []);
  assert.deepEqual(await two.frame.locator('figure').evaluateAll((all) =>
    all.map((figure) => figure.querySelectorAll('.dobby-links-thing').length)), [15, 15]);
  await two.end();
});
