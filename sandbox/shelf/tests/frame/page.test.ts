import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { after, before, test } from 'node:test';
import type { Frame } from 'playwright-core';
import { calc, type Stage, stage } from './stage.ts';

const AXE = readFileSync(createRequire(import.meta.url).resolve('axe-core/axe.min.js'), 'utf8');
const PHONE = { viewport: { width: 390, height: 844 } };
const GOOD = ['loan', 'places', 'arabic', 'family', 'sheet', 'own'];

let show: Stage;
before(async () => { show = await stage(); });
after(() => show.end());

const headline = (frame: Frame) => frame.locator('h1').innerText();
const faults = (frame: Frame) => frame.evaluate(() => window.dobby.faults);

for (const name of GOOD) {
  test(`${name}: nothing wrong at any width, in light and dark`, async () => {
    for (const colorScheme of ['light', 'dark'] as const) {
      for (const width of [1440, 768, 390]) {
        const { page, frame, wrong } = await show.framed(name, { colorScheme, viewport: { width, height: 900 } });
        const about = `${name} at ${width}, ${colorScheme}`;
        assert.deepEqual(await faults(frame), [], about);
        const tooWide = await frame.evaluate(() => document.documentElement.scrollWidth - innerWidth);
        assert.ok(tooWide <= 0, `${about}: ${tooWide}px too wide`);
        await frame.evaluate(AXE);
        const found: string[] = await frame.evaluate(`axe.run(document, {
          runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'],
        }).then(({ violations }) => violations.map(({ id, nodes }) => id + ' ' + nodes[0].html))`);
        assert.deepEqual(found, [], about);
        assert.deepEqual(wrong, [], about);
        await page.context().close();
      }
    }
  });
}

test('a value in the headline: words, chart and colour follow it', async () => {
  const { page, frame } = await show.framed('loan');
  assert.match(await headline(frame), /^Take ten years, if you expect about −\s*4\.0 %/);
  assert.equal(await frame.locator('output[name=later].dobby-set').count(), 0);
  for (let i = 0; i < 4; i += 1) await frame.getByRole('button', { name: 'More' }).click();
  assert.match(await headline(frame), /^Take fifteen years.*6\.0 %/s);
  assert.equal(await frame.locator('output[name=later].dobby-set').count(), 1);
  await frame.getByText('At 7 percent').click();
  assert.equal(await frame.getByText('At 7 percent').getAttribute('aria-pressed'), 'true');
  assert.equal(await frame.locator('[type=range]').inputValue(), '7');
  assert.equal(await frame.locator('output[name=gap] .dobby-v').innerText(), '15,750');
  const box = await frame.locator('figure svg').boundingBox();
  assert.ok(box);
  await page.mouse.click(box.x + 66, box.y + 100); // the left end of the axis
  assert.equal(await frame.locator('[type=range]').inputValue(), '1');
  await page.context().close();
});

test('a half typed figure is no figure yet, and "That is right" makes a guess the person’s', async () => {
  const { page, frame } = await show.framed('loan');
  const pay = frame.locator('[name=pay]');
  for (const words of ['', '15']) {
    await pay.fill(words);
    assert.equal(await frame.evaluate(() => window.dobby.values().pay), null);
    assert.equal(await pay.isVisible(), true, 'the question stays until it is answered');
  }
  await frame.evaluate(() => window.dobby.set({ pay: null }));
  await frame.getByRole('button', { name: 'More' }).click();
  assert.equal(await pay.inputValue(), '1500');
  await frame.getByText('That is right').click();
  assert.deepEqual(await frame.evaluate(() => [...window.dobby.changed]), ['later', 'pay']);
  assert.equal(await pay.isVisible(), false);
  await page.context().close();
});

test('a field that begins empty has no result until it has a figure, and can be emptied for the next one', async () => {
  const { page, frame } = await show.framed('empty');
  const field = frame.locator('[name=weight]');
  const result = frame.locator('#result');
  const type = async (words: string) => { await field.fill(''); await field.pressSequentially(words); };
  assert.deepEqual(await faults(frame), []);
  assert.equal(await result.isVisible(), false);
  assert.equal(await frame.getByRole('button', { name: 'Next' }).getAttribute('aria-pressed'), null);
  await type('8');
  assert.equal(await field.inputValue(), '8', 'what is half typed stays');
  assert.equal(await result.isVisible(), false);
  await type('86');
  assert.equal(await result.innerText(), 'Give 172');
  await type('900');
  await field.press('Tab');
  assert.equal(await result.isVisible(), false, 'nothing is said about a figure beyond its limits');
  await type('50');
  await frame.getByRole('button', { name: 'Next' }).click();
  assert.equal(await field.inputValue(), '');
  assert.equal(await result.isVisible(), false);
  assert.deepEqual(await faults(frame), []);
  await page.context().close();
});

test('a field that began with a figure stays empty when it is emptied, until somebody gives it one', async () => {
  const main = `<h1>How much?</h1><p>Take <output name="n" data-step="1"></output> of these.</p>
    <label>N <input type="number" name="n" min="10" max="50" step="1" value="20"></label>
    <label>M <input type="number" name="m" min="1" max="9" step="1" value="2"></label>
    <p id="result" data-when="known">So <output name="sum"></output></p>
    <figure data-chart="across" data-x="n" data-y="sum"></figure>`;
  const more = calc('const known = now.n !== null && now.m !== null; return { known, sum: known ? now.n * now.m : null };');
  const { frame, faults: found, end } = await show.open(main, { more });
  const [n, m] = [frame.locator('input[name=n]'), frame.locator('[name=m]')];
  const line = frame.locator('figure path[stroke="var(--text)"]');
  assert.equal(await line.count(), 1);
  for (const field of [n, m]) {
    await field.fill('');
    await field.press('Tab');
    assert.equal(await field.inputValue(), '');
    assert.equal(await frame.locator('#result').isVisible(), false);
    assert.equal(await line.count(), 0, 'a line without a figure would be made up');
    assert.deepEqual(await found(), []);
    if (field === m) break;
    await m.fill('3');
    assert.equal(await n.inputValue(), '', 'another field does not bring the old figure back');
    await frame.getByRole('button', { name: 'More' }).click();
    assert.equal(await frame.locator('#result').innerText(), 'So 30');
  }
  await end();
  const { page: alone } = await show.fromDisk('made');
  await alone.locator('input[name=n]').fill('');
  await alone.reload();
  assert.equal(await alone.locator('input[name=n]').inputValue(), '', 'nor does opening the page again');
  assert.deepEqual(await alone.evaluate(() => window.dobby.faults), []);
  await alone.context().close();
});

test('no result stands beside a figure that it was not worked out for', async () => {
  const main = `<h1>How much?</h1><p>Take <output name="n" data-step="2"></output></p>
    <label>N <input type="number" name="n" min="1" max="81" step="2" value="47"></label>
    <p id="result" data-when="known">So <output name="twice"></output></p>`;
  const { frame, end } = await show.open(main, { more: calc('return { known: now.n !== null, twice: now.n * 2 };') });
  const [field, result] = [frame.locator('input[name=n]'), frame.locator('#result')];
  await field.fill('500');
  assert.equal(await field.inputValue(), '500', 'what is typed stays while it is typed');
  assert.equal(await result.isVisible(), false);
  await field.press('Tab');
  assert.deepEqual([await field.inputValue(), await result.innerText()], ['81', 'So 162']);
  for (const [name, figure] of [['More', '3'], ['Less', '1']] as const) {
    await field.fill('');
    await frame.getByRole('button', { name }).click();
    assert.equal(await field.inputValue(), figure, 'a step of the field, also from nothing');
  }
  await end();
});

test('the classes of a page mean what the page says, on a phone and on paper', async () => {
  const names = ['slip', 'open', 'on', 'no', 'by', 'near', 'box', 'line', 'n', 'broken', 'set', 'paper', 'more'];
  const parts = names.map((name) => `<p class="${name}">${name}</p>`).join('');
  const { frame, page, end } = await show.open(`<h1>Mine</h1><p>plain</p>${parts}`, { width: 390 });
  for (const media of ['screen', 'print'] as const) {
    await page.emulateMedia({ media });
    const looks: string[] = await frame.evaluate(() => [...document.querySelectorAll('p')].map((part) => {
      const { display, position, border, padding, margin, fontSize, textAlign } = getComputedStyle(part);
      return [display, position, border, padding, margin, fontSize, textAlign].join();
    }));
    assert.equal(new Set(looks).size, 1, `${media}: ${looks.join('\n')}`);
  }
  await end();
});

test('the shelf names the words that it does not have in the language of a page, and only those', async () => {
  const main = `<h1>Montako?</h1><p><output name="n" data-step="1"></output></p>
    <label>N <input type="range" name="n" min="1" max="5" value="2"></label>
    <button data-copy="h1">Kopioi</button>`;
  const words = async (lang: string, data = {}) => {
    const { frame, end } = await show.open(main, { lang, data });
    const found = await frame.evaluate(() => window.dobby.english);
    await end();
    return found.sort();
  };
  assert.deepEqual(await words('fi'), ['Copied', 'Less', 'More']);
  assert.deepEqual(await words('fi', { 'shelf-words': { Copied: 'Kopioitu', Less: 'Vähemmän' } }), ['More']);
  // One that lost its number, or was never written, would be read by somebody.
  assert.deepEqual(await words('fi', { 'shelf-words': { Copied: 'Kopioitu #', Less: '…', More: 3 } }), ['Copied', 'Less', 'More']);
  assert.deepEqual(await words('pt-BR'), []);
  assert.deepEqual(await words('en'), []);
});

test('a source: the app shows it, and where no app answers the page does', async () => {
  const { page, frame, messages } = await show.framed('loan');
  const claim = frame.getByRole('button', { name: 'You may leave' });
  assert.equal(await claim.locator('sup').innerText(), '2 1');
  await claim.focus();
  await page.keyboard.press('Enter');
  const slip = frame.getByRole('dialog');
  await slip.waitFor();
  assert.match(await slip.innerText(), /Notice may be given.*page 5, read today.*If wrong\s+The turning/s);
  assert.deepEqual((await messages('claim', 1)).map(({ ids }) => ids), [['c2', 'c1']]);
  await page.keyboard.press('Escape');
  assert.equal(await slip.count(), 0);
  assert.equal(await claim.evaluate((element) => element === document.activeElement), true);
  assert.equal((await messages('escape', 0)).length, 0);

  await page.evaluate(() => { window.answers = true; });
  await claim.click();
  await page.waitForTimeout(500);
  assert.equal(await slip.count(), 0);
  // Only the page knows how a figure was worked out.
  await frame.locator('[data-why]').click();
  assert.match(await slip.innerText(), /Worked out\s+Debt of the one/);
  await page.context().close();
});

test('a cell that rests on a source stays a cell', async () => {
  const { page, frame } = await show.framed('loan');
  assert.equal(await frame.locator('td[role]').count(), 0);
  assert.equal(await frame.locator('td > [role=button]').innerText(), 'Rate now1');
  await page.context().close();
});

test('the ways out of the frame', async () => {
  const { page, frame, messages } = await show.framed('loan');
  await frame.getByText('say the terms').click();
  await frame.getByText('0000 1234').click();
  assert.deepEqual((await messages('go', 2)).map(({ address }) => address), ['https://bank.example/terms', 'tel:+4400001234']);
  await frame.getByText('Copy the letter').click();
  await frame.getByRole('button', { name: 'Copied' }).waitFor();
  await frame.getByText('Copy the letter').waitFor();
  // Here the browser lets the frame copy, so the app is not asked. It can be pasted anywhere.
  assert.deepEqual(await messages('copy', 0), []);
  await page.evaluate(() => {
    const field = document.createElement('textarea');
    document.body.append(field);
    field.focus();
  });
  await page.keyboard.press('Control+V');
  assert.match(await page.locator('textarea').inputValue(), /^Dear Kestrel Bank/);
  await page.context().close();
});

test('a file and a picture go to the app as they are, in the words of the page', async () => {
  const { page, frame, messages } = await show.framed('own');
  await page.evaluate(() => { window.done = true; });
  await frame.locator('#save').click();
  await frame.getByRole('button', { name: 'Tallennettu' }).waitFor();
  assert.deepEqual(await messages('file', 1), [{ dobby: 1, id: -1, kind: 'file', name: 'rain.csv', bytes: 'year,mm\n2025,70\n' }]);
  await frame.locator('#picture').click();
  await frame.getByRole('button', { name: 'Kopioitu' }).waitFor();
  assert.match(String((await messages('copy', 1))[0]?.picture), /^.PNG/);
  await page.context().close();
});

test('nothing is called saved or copied before the app says that it was', async () => {
  const { page, frame, messages } = await show.framed('own');
  await frame.evaluate(() => {
    document.execCommand = () => false; // as in a browser that lets a frame copy nothing
    document.body.append(window.dobby.html('button', { id: 'words', onclick: ({ target }: Event) => window.dobby.copy('Terve', target as HTMLElement) }, 'Kopioi sanat'));
  });
  const answer = (id: unknown, done: boolean) => page.evaluate(([one, was]) =>
    frames[0]?.postMessage({ dobby: 1, kind: 'copy', id: one, done: was }, '*'), [id, done]);
  for (const [button, kind, own, words] of [['#save', 'file', 'Tallenna', 'Tallennettu'],
    ['#picture', 'copy', 'Kopioi kuva', 'Kopioitu'], ['#words', 'copy', 'Kopioi sanat', 'Kopioitu']] as const) {
    const before = (await messages(kind, 0)).length;
    await frame.locator(button).click();
    const id = (await messages(kind, before + 1)).at(-1)?.id;
    assert.equal(typeof id, 'number');
    await answer(1, true); // one that the script of the preview may be waiting for
    await answer(id, false);
    await page.waitForTimeout(100);
    assert.equal(await frame.locator(button).innerText(), own);
    await page.evaluate(() => { window.done = true; });
    await frame.locator(button).click();
    await frame.locator(button).getByText(words, { exact: true }).waitFor();
    await page.evaluate(() => { delete window.done; });
  }
  await page.context().close();
});

test('a script of the page draws regions and years, and both follow the state', async () => {
  const { page, frame } = await show.framed('own');
  await frame.locator('.dobby-map-region').last().click();
  assert.equal(await frame.locator('.dobby-map-region.dobby-on title').textContent(), 'South');
  await frame.locator('#map svg').focus();
  await page.keyboard.press('ArrowRight');
  assert.equal(await frame.locator('.dobby-map-region.dobby-on title').textContent(), 'North');
  const late = () => frame.locator('#years rect[fill="var(--one)"]').count();
  assert.equal(await late(), 3);
  await frame.locator('input').fill('2019');
  assert.equal(await late(), 1);
  await page.context().close();
});

test('places: a way to the chosen one, no point for one that is not known, a sentence for none', async () => {
  const { page, frame } = await show.framed('places');
  assert.deepEqual((await frame.locator('.dobby-map-mark text').allTextContents()).sort(), ['1', '2']);
  assert.equal(await frame.locator('.dobby-map-walk').count(), 1);
  assert.equal(await frame.locator('.dobby-map-area').count(), 1);
  assert.match(await frame.locator('figure svg').innerHTML(), /somewhere in here/);
  assert.match(await frame.locator('figure svg').innerHTML(), /Invented for this test/);
  assert.match(await frame.locator('[data-place=lost]').innerText(), /Not on the map/);
  assert.match(await frame.locator('figure svg').innerHTML(), /in the sun by then/);
  await frame.locator('select').selectOption('18:00');
  assert.doesNotMatch(await frame.locator('figure svg').innerHTML(), /in the sun by then/);
  await frame.locator('[data-place=old]').click();
  // This is what somebody hears who does not see the page.
  await frame.locator('[aria-live]', { hasText: 'Another bench will do at 18:00' }).waitFor({ state: 'attached' });
  assert.equal(await frame.locator('.dobby-map-walk').count(), 0);
  await frame.locator('figure svg').focus();
  await page.keyboard.press('ArrowRight');
  assert.equal(await frame.locator('li.dobby-on h3').innerText(), 'The oak');
  await page.context().close();
});

test('on a phone the button of a map stands on the map', async () => {
  const { page, frame } = await show.framed('places', PHONE);
  const [figure, button] = [
    await frame.locator('figure').boundingBox(), await frame.getByRole('button', { name: 'Closer' }).boundingBox()];
  assert.ok(figure && button && button.y >= figure.y && button.x + button.width <= figure.x + figure.width);
  assert.deepEqual([figure.x, figure.width], [0, 390]);
  await frame.getByRole('button', { name: 'Closer' }).click();
  await frame.getByRole('button', { name: 'All of it' }).waitFor();
  await page.context().close();
});

test('of 400 places nine have numbers, and the others can be found', async () => {
  const ids = Array.from({ length: 400 }, (_, index) => `p${index + 1}`);
  const at = (index: number) => [((index * 37) % 760) - 380, ((index * 91) % 760) - 380];
  show.writeRecord('many.json', {
    half: 400, credit: 'Invented for this test',
    places: Object.fromEntries(ids.map((id, index) => [id, { at: at(index) }])),
  });
  show.write('many', `<!doctype html><html lang="en"><title>Many</title>
    <link rel="stylesheet" href="shelf/dobby.css"><script src="shelf/dobby.js"></script>
    <main><h1>Many</h1><figure data-map="#list" data-ground="all"></figure><ol class="dobby-places" id="list" data-pick="one">
    ${ids.map((id) => `<li data-place="${id}"><h3>Shop ${id}</h3>`).join('')}</ol></main>
    <!-- record many.json as all --></html>`);
  const { page, frame } = await show.framed('many');
  assert.deepEqual(await faults(frame), []);
  assert.equal(await frame.locator('.dobby-map-mark').count(), 9);
  assert.equal(await frame.locator('.dobby-map-dot').count(), 391);
  await frame.getByText('The other 391').click();
  await frame.getByRole('searchbox').fill('shop P123');
  assert.equal(await frame.locator('.dobby-more li:visible').count(), 1);
  await frame.locator('.dobby-more li:visible').click();
  assert.equal(await frame.locator('.dobby-map-mark.dobby-on').count(), 1);
  await page.context().close();
});

test('nothing found is a sentence and no drawing', async () => {
  show.write('none', `<!doctype html><html lang="en"><title>None</title>
    <link rel="stylesheet" href="shelf/dobby.css"><script src="shelf/dobby.js"></script>
    <main><h1>No bakery opens on 1 January</h1><figure data-map="#list" data-ground="streets"></figure>
    <ol id="list" data-pick="one"></ol></main><!-- record places.json as streets --></html>`);
  const { page, frame } = await show.framed('none');
  assert.equal(await frame.locator('figure').count(), 0);
  assert.deepEqual(await faults(frame), []);
  await page.context().close();
});

test('right to left: words turn, telephone numbers and drawings do not', async () => {
  const { page, frame } = await show.framed('arabic', PHONE);
  const style = (selector: string) =>
    frame.locator(selector).first().evaluate((element) => getComputedStyle(element).direction);
  assert.deepEqual(await Promise.all(['h1', 'a.dobby-call', 'figure svg'].map(style)), ['rtl', 'ltr', 'ltr']);
  assert.match(await frame.locator('figure svg').innerHTML(), /في مكان ما هنا/);
  await frame.locator('[data-c]').click();
  assert.match(await frame.getByRole('dialog').innerText(), /يستند إلى/);
  await page.context().close();
});

test('how things hang together: a doubt is dashed, and pressing says which link', async () => {
  const { page, frame } = await show.framed('family');
  assert.equal(await frame.locator('.dobby-links-line').count(), 4);
  assert.equal(await frame.locator('.dobby-links-line.dobby-doubtful').count(), 1);
  await frame.getByRole('button', { name: 'whose son' }).click();
  assert.equal(await frame.locator('.dobby-links-line.dobby-on.dobby-doubtful').count(), 1);
  assert.equal(await frame.locator('li.dobby-on h3').innerText(), 'Emil was Otto’s son');
  await page.context().close();
});

test('a sheet: white in the dark, as wide as the window, without the line beside it', async () => {
  const { page, frame } = await show.framed('sheet', { colorScheme: 'dark', ...PHONE });
  const sheet = frame.locator('main').first();
  assert.equal(await sheet.evaluate((main) => getComputedStyle(main).backgroundColor), 'rgb(255, 255, 255)');
  assert.equal(await sheet.evaluate((main) => getComputedStyle(main).color), 'rgb(35, 41, 45)');
  const width = (await sheet.boundingBox())?.width ?? 0;
  assert.ok(width > 340 && width <= 390, `${width}px`);
  assert.equal(await frame.locator('sup.dobby-c').count(), 0);
  await page.context().close();

  const { page: alone, wrong } = await show.fromDisk('sheet', { colorScheme: 'dark' });
  const paper = (await alone.pdf({ format: 'A4' })).toString('latin1');
  assert.equal(paper.match(/\/Type\s*\/Page\b/g)?.length, 2);
  await alone.emulateMedia({ media: 'print' });
  assert.equal(await alone.locator('aside').isVisible(), false);
  assert.equal(await alone.locator('h1').isVisible(), true);
  assert.deepEqual(wrong, []);
  await alone.context().close();
});

test('a paragraph keeps its distance from the table before it, on a sheet and in a box that scrolls', async () => {
  const table = '<table><tr><th>Fern<td>200 ml</table>';
  const { frame, end } = await show.open(
    `${table}<p>Water in the morning.</p><div class="dobby-scroll">${table}</div><p>Not at noon.</p>`,
    { as: 'class="dobby-paper"' });
  const gaps = await frame.evaluate(() => [...document.querySelectorAll('table')].map((each) =>
    ((each.closest('.dobby-scroll') ?? each).nextElementSibling?.getBoundingClientRect().top ?? 0)
      - each.getBoundingClientRect().bottom));
  assert.deepEqual(gaps, [16, 16]);
  await end();
});

test('on paper a page keeps its words, folds nothing away and leaves the buttons out', async () => {
  const { page } = await show.fromDisk('loan', { colorScheme: 'dark' });
  await page.emulateMedia({ media: 'print', colorScheme: 'dark' });
  await page.evaluate(() => dispatchEvent(new Event('beforeprint')));
  assert.equal(await page.getByText('At 7 percent').isVisible(), true);
  assert.equal(await page.getByRole('button', { name: 'More' }).isVisible(), false);
  assert.equal(await page.getByText('Notice may be given after ten years.').isVisible(), true);
  assert.equal(await page.locator('main').evaluate((main) => getComputedStyle(main).color), 'rgb(35, 41, 45)');
  await page.evaluate(() => dispatchEvent(new Event('afterprint')));
  assert.equal(await page.locator('details').getAttribute('open'), null);
  await page.context().close();
});

test('from disk a page remembers what was set, and shows its sources itself', async () => {
  const { page } = await show.fromDisk('loan');
  await page.getByText('At 7 percent').click();
  await page.reload();
  assert.match(await page.locator('h1').innerText(), /^Take fifteen years/);
  await page.locator('[data-c="c2 c1"]').click();
  assert.equal(await page.getByRole('dialog').isVisible(), true);
  await page.context().close();
});

test('each fault is named, half sentences are left out, and the rest of the page stands', async () => {
  const { page, frame, wrong } = await show.framed('careless');
  assert.deepEqual((await faults(frame)).map((each) => each.replace(/(data-show: ).*/, '$1…')).sort(), [
    'data-chart: there is no field called interest',
    'data-links: data-links speaks of #nothing, which is not here',
    'data-map: there is no record of streets called city',
    'data-show: …',
    'headline: nothing stands in it for these values',
    'output diff: no value',
    'output saving: no value',
    'source c9: not on record',
  ]);
  assert.equal(await frame.locator('figure').count(), 0);
  assert.equal(await frame.locator('#cost').isVisible(), false);
  assert.equal(await frame.getByText('North Bank answers the same day.').isVisible(), true);
  assert.equal(await frame.getByText('At 6 percent').isDisabled(), true);
  assert.deepEqual(wrong, []);
  await page.context().close();
});

test('the words of a page, in the state it is in', async () => {
  const { page, frame } = await show.framed('loan');
  await frame.getByText('At 7 percent').click();
  assert.equal(await frame.evaluate(() => window.dobby.markdown()), `# Take fifteen years, if you expect about 7.0 %

That leaves you **€15,750 better off**. At 7 percent it is the other way round.

I guessed that you pay €1500 a month.

| What | 10 years |
| --- | --- |
| Rate now[^c1] | 3.45 % |

You may leave after ten years[^c2][^c1], [say the terms](https://bank.example/terms). Ring 0000 1234.

Dear Kestrel Bank, please send the offer again.`);
  await page.context().close();
});
