// What the checker does inside of a page, as somebody would who uses it. Everything here also works
// on a page without the shelf, unless it says so.
window.dobbyCheck = (() => {
  const all = (selector) => [...document.querySelectorAll(selector)];
  const changed = (field) => {
    field.dispatchEvent(new Event('input', {bubbles: true}));
    field.dispatchEvent(new Event('change', {bubbles: true}));
  };

  // --- Values that a field can have

  const FIELDS = ':is(main, aside) :is(input, select, textarea)[name]';
  const spread = (last) =>
    [...new Set(Array.from({length: 61}, (_, n) => Math.round(last * n / 60)))];
  function steps(field, low, high) {
    if (!(high > low)) return [];
    const step = Number(field.step) || (high - low) / 60;
    const count = Math.floor((high - low) / step + 1e-6);
    return spread(count).map((n) => Number((low + n * step).toPrecision(14)));
  }
  /** At most 61 of them, or none where they cannot be listed. */
  function listed(field) {
    if (field.type === 'checkbox') return [false, true];
    if (field.type === 'radio') return [field.value];
    if (field.localName === 'select') {
      return spread(field.options.length - 1).map((at) => field.options[at]?.value ?? '');
    }
    return ['range', 'number'].includes(field.type) ? steps(field, Number(field.min), Number(field.max)) : [];
  }
  const day = (more) => {
    const date = new Date();
    date.setDate(date.getDate() + more);
    const two = (part) => String(part).padStart(2, '0');
    return `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
  };
  /** Three that somebody might type, for a field that has no list. */
  function typed(field) {
    if (field.type === 'number') return steps(field, Number(field.min), Number(field.min) + 100 * (Number(field.step) || 1));
    if (field.type === 'time') return ['11:00', '12:00', '13:00'];
    if (field.type === 'date') return [0, 1, 2].map(day);
    if (field.type === 'datetime-local') return [0, 1, 2].map((more) => `${day(more)}T12:00`);
    if (field.type === 'month') return [0, 1, 2].map((more) => day(31 * more).slice(0, 7));
    return ['11', '23', '37'];
  }

  // --- Its values, one after the other. Only with the shelf

  /** First everything at once, each at the end that is further from where it begins. Then what the
   *  sentences set, one thing at a time, and each number field without its figure. */
  function tries() {
    const everything = {}, single = [], emptied = [];
    for (const field of all(FIELDS)) {
      const values = listed(field), now = dobby.now[field.name];
      for (const value of values) if (value !== now) single.push({set: {[field.name]: value}});
      const far = typeof now === 'number' && now - values[0] > values.at(-1) - now
        ? values[0] : values.at(-1);
      if (values.length && far !== now) everything[field.name] = far;
      if (field.type === 'number' && !field.hidden && now !== null) emptied.push({empty: field.name});
    }
    const said = all('[data-show]:not([disabled])').map((each) => ({set: JSON.parse(each.dataset.show)}));
    return [...(Object.keys(everything).length ? [{set: everything}] : []), ...said, ...single, ...emptied];
  }
  const asItBegan = () => dobby.set(Object.fromEntries(
    [...dobby.changed, ...all(FIELDS).map(({name}) => name)].map((name) => [name, null])));
  function attempt({set, empty}) {
    asItBegan();
    if (set) dobby.set(set);
    for (const field of all(FIELDS).filter((each) => each.name === empty)) {
      field.value = '';
      changed(field);
    }
  }

  // --- What comes of a field on a phone. Only with the shelf

  /** The fields whose results are out of sight while somebody sets them. The other fields have a
   *  value meanwhile, as a page may wait for all of them before it shows a result. */
  function unseen() {
    const each = {};
    for (const field of all(FIELDS)) {
      const values = listed(field).length || field.type === 'radio' ? listed(field) : typed(field);
      (each[field.name] ??= []).push(...values.filter((value) => value !== dobby.now[field.name]));
    }
    const names = Object.keys(each).filter((name) => each[name].length);
    const filled = Object.fromEntries(names.map((name) => [name, each[name][Math.floor(each[name].length / 2)]]));
    const missed = names.filter((name) => !isSeen(name, [each[name][0], each[name].at(-1)], filled));
    asItBegan();
    return missed;
  }
  /** Something that the headline says too, if the headline changes, and else anything that does. A
   *  name that is only repeated somewhere is no result. */
  function isSeen(name, values, filled) {
    dobby.set(filled);
    const field = all(FIELDS).find((each) => each.name === name);
    const isWords = field.localName === 'textarea' || field.type === 'text';
    if (isWords) dobby.set({[name]: values[0]}); // the other fields hold the same word as this one
    const place = field.closest('label') ?? field;
    if (!place.getClientRects().length) return true;
    place.scrollIntoView({block: 'center', behavior: 'instant'});
    const parts = all('output[name], [data-when], main svg').filter((part) => part.getAttribute('name') !== name);
    const look = (value) => parts.map((part) => {
      const {top, bottom, height} = part.getBoundingClientRect();
      const words = part.localName === 'svg' ? part.outerHTML : part.textContent;
      return {says: height ? words.replaceAll(isWords ? value : '', '') : '', seen: height > 0 && bottom > 0 && top < innerHeight};
    });
    const about = (part) => part.getAttribute('name') ?? part.dataset.when;
    const before = look(values[0]);
    const moved = new Set(), seen = new Set();
    for (const value of values) {
      dobby.set({[name]: value});
      for (const [at, now] of look(value).entries()) {
        if (now.says === before[at].says) continue;
        moved.add(parts[at]);
        if (now.seen || before[at].seen) seen.add(parts[at]);
      }
    }
    const inHeadline = [...moved].filter((part) => part.closest('h1')).map(about);
    if (!inHeadline.length) return seen.size > 0 || !moved.size;
    return [...seen].some((part) => inHeadline.includes(about(part)));
  }

  // --- The next case

  const NOT_FILLED_IN = /^(range|search|file|hidden|password|color|button|submit|reset|image)$/;
  /** What somebody fills in. A slider and a list without an empty choice always have a value: they
   *  are settings. All choices of one question count once. */
  function toFillIn() {
    const groups = new Map();
    for (const field of all('input, select, textarea')) {
      if (NOT_FILLED_IN.test(field.type) || field.hidden || field.disabled || field.readOnly) continue;
      if (field.localName === 'select' && ![...field.options].some(({value}) => value === '')) continue;
      const key = field.type === 'radio' ? field.name : field;
      groups.set(key, [...(groups.get(key) ?? []), field]);
    }
    return [...groups.values()];
  }
  const isNothing = (value) => value === '' || Number(value) === 0;
  const isFilled = (group) => group.some((field) =>
    ['checkbox', 'radio'].includes(field.type)
      ? field.checked && (field.type === 'checkbox' || !isNothing(field.value)) : !isNothing(field.value));
  function fillIn(group) {
    const [field] = group;
    if (field.type === 'checkbox') field.checked = true;
    else if (field.type === 'radio') {
      const wanted = group.findLast(({value}) => !isNothing(value));
      if (!wanted) return;
      wanted.checked = true;
      return changed(wanted);
    } else if (field.localName === 'select') {
      field.value = [...field.options].findLast(({value, disabled}) => value !== '' && !disabled)?.value ?? '';
    } else {
      const values = (listed(field).length ? listed(field) : typed(field)).filter((value) => !isNothing(value));
      field.value = values[Math.floor(values.length / 2)] ?? '';
    }
    changed(field);
  }
  /** Fills in what is empty, and names everything that is filled in then. */
  function fillInAll() {
    for (const group of toFillIn()) if (!isFilled(group)) fillIn(group);
    return toFillIn().filter(isFilled)
      .map(([field]) => field.name || field.id || field.getAttribute('aria-label') || field.type);
  }
  const countFilled = () => toFillIn().filter(isFilled).length;
  const pressed = new Set();
  const buttons = () => all('button, [role=button], [data-show], input[type=button], input[type=reset], a[href="#"]')
    .filter((each) => !each.disabled && !each.matches('[data-copy], [data-print]')
      && !each.closest('[hidden], dialog:not([open]), [data-c], [data-why]'));
  const pause = (ms) => new Promise((ready) => setTimeout(ready, ms));
  let leaving = false;
  function readyToPress() {
    addEventListener('submit', (event) => event.preventDefault(), true);
    addEventListener('beforeunload', () => { leaving = true; });
    window.print = () => {};
  }
  /** Presses a button that was not pressed yet, and a second time if that did not leave fewer than
   *  `few`, as some want to be sure. `before` is how many were pressed, also before the page was
   *  opened anew. Returns how many stay filled in, or null without such a button. */
  async function pressNext([few, before]) {
    if (!pressed.size) {
      readyToPress();
      buttons().slice(0, before).forEach((each) => pressed.add(each));
    }
    const button = buttons().find((each) => !pressed.has(each));
    if (!button) return null;
    pressed.add(button);
    for (let press = 0; press < 2 && countFilled() >= few && button.isConnected && !leaving; press += 1) {
      button.click();
      await pause(50);
    }
    if (leaving) await pause(5000); // the page opens anew, and this ends with it
    return countFilled();
  }

  // --- The clock

  /** Fills in what is typed or chosen from a list. A tick may note its own time, and that stays. */
  function fillInForClock() {
    toFillIn().filter(([{type}]) => !['checkbox', 'radio'].includes(type)).forEach(fillIn);
  }
  /** The lines with a figure that can be read now. */
  const lines = () => [document.body.innerText, ...all('svg text').map((each) => each.textContent)]
    .flatMap((words) => words.split('\n')).map((line) => line.trim()).filter((line) => /\p{Nd}/u.test(line));

  // --- Its styles. Only with the shelf

  /** Those that a page may use, and so may change. The shelf gives the others itself. */
  const FOR_PAGES = ['box', 'line', 'blank', 'n', 'scroll', 'small', 'words', 'call', 'unsure', 'doubt', 'noprint',
    'beside', 'stay', 'paper', 'whole', 'places', 'halo', 'sr', 'as-is', 'ui'].map((name) => `dobby-${name}`);
  /** Other classes in the page's own styles that the shelf has too. */
  function sharedClasses() {
    const text = ({ownerNode}) => ownerNode?.textContent.trim() ?? '';
    const classesIn = (rules) => [...rules].flatMap((rule) => [
      ...(rule.selectorText ?? '').replace(/"[^"]*"/g, '').matchAll(/\.([a-z_][\w-]*)/gi)].map(([, name]) => name)
      .concat(rule.cssRules ? classesIn(rule.cssRules) : []));
    const sheets = [...document.styleSheets];
    const shelf = new Set(sheets.filter((sheet) => text(sheet).startsWith("/*! Dobby's"))
      .flatMap((sheet) => classesIn(sheet.cssRules)));
    const own = sheets.filter((sheet) => !text(sheet).startsWith('/*!')).flatMap((sheet) => classesIn(sheet.cssRules));
    return [...new Set(own)].filter((name) => shelf.has(name) && !FOR_PAGES.includes(name));
  }

  return {tries, attempt, unseen, fillInAll, pressNext, countFilled, fillInForClock, lines, sharedClasses};
})();
