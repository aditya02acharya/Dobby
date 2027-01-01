// Runs first in every page that Dobby previews, inside a frame that has no origin of its own. It
// keeps in memory what such a page cannot store, tells the web app when the page fails, lets a person
// point at a part, and asks the app for what the frame may not do: open a link, save a file, copy. The
// page can send the same messages, so the web app trusts none of them but one: see "Presses".
(() => {
  if (window === parent) return; // opened by itself, or the page around the frame
  document.currentScript?.remove();
  const app = parent; // the page can put something else in the place of `parent`
  const say = (message) => app.postMessage({ dobby: 1, ...message }, '*');
  const short = (words, most) => {
    const line = String(words || '').replace(/\s+/g, ' ').trim();
    return line.length > most ? `${line.slice(0, most - 1)}…` : line;
  };

  // --- Presses -----------------------------------------------------------------------------------

  // The first message of the frame has a key that the page never sees, as nothing of it has run yet.
  // With it the app knows a press that a person made from one that the page only claims.
  const key = [...crypto.getRandomValues(new Uint32Array(4))].join('-');
  say({ kind: 'opened', key });
  let told = false;
  const pressed = (event) => {
    if (!event.isTrusted || event.repeat) return;
    // A click follows a finger or a key that was told already, except from a program that presses for somebody.
    if (event.type !== 'click' || !told) say({ kind: 'pressed', key });
    told = event.type !== 'click';
  };
  for (const type of ['pointerdown', 'keydown', 'click']) addEventListener(type, pressed, true);

  // --- Storage -----------------------------------------------------------------------------------

  const memory = () => {
    const kept = new Map();
    const methods = {
      getItem: (key) => kept.get(String(key)) ?? null,
      setItem: (key, value) => void kept.set(String(key), String(value)),
      removeItem: (key) => void kept.delete(String(key)),
      clear: () => kept.clear(),
      key: (at) => [...kept.keys()][at] ?? null,
    };
    return new Proxy(methods, {
      get: (_, key) => (key === 'length' ? kept.size : methods[key] ?? kept.get(key)),
      set: (_, key, value) => (kept.set(key, String(value)), true),
      has: (_, key) => key in methods || kept.has(key),
      deleteProperty: (_, key) => (kept.delete(key), true),
      ownKeys: () => [...kept.keys()],
      getOwnPropertyDescriptor: (_, key) => kept.has(key)
        ? { value: kept.get(key), writable: true, enumerable: true, configurable: true }
        : undefined,
    });
  };
  for (const name of ['localStorage', 'sessionStorage']) {
    try {
      void window[name];
    } catch {
      Object.defineProperty(window, name, { value: memory(), configurable: true });
    }
  }
  try {
    void document.cookie;
  } catch {
    const cookies = new Map();
    Object.defineProperty(document, 'cookie', {
      configurable: true,
      get: () => [...cookies].map(([name, value]) => `${name}=${value}`).join('; '),
      set: (line) => {
        const [pair, ...rest] = String(line).split(';');
        const [name, ...value] = pair.split('=');
        const gone = rest.some((each) => /^\s*max-age\s*=\s*(0|-)/i.test(each));
        if (gone) cookies.delete(name.trim());
        else cookies.set(name.trim(), value.join('=').trim());
      },
    });
  }

  // --- Faults ------------------------------------------------------------------------------------

  let failed = false; // the first fault is usually the reason for the others
  const fail = (text) => {
    if (failed) return;
    failed = true;
    say({ kind: 'failed', text: short(text, 300) });
  };
  addEventListener('error', (event) => fail(event.message));
  addEventListener('unhandledrejection', (event) => fail(event.reason?.message || event.reason));
  addEventListener('securitypolicyviolation', (event) => {
    if (/^(https?|wss?):/.test(event.blockedURI)) {
      fail(`It asks for ${event.blockedURI}, and nothing from outside can be reached here.`);
    }
  });

  // --- Ways out ----------------------------------------------------------------------------------

  const waiting = new Map(); // what the app was asked, until it says whether it was done
  let asked = 0;
  const ask = (message) => new Promise((resolve) => {
    asked += 1;
    waiting.set(asked, resolve);
    say({ id: asked, ...message });
  });
  addEventListener('message', ({ source, data }) => {
    if (source !== app || data?.dobby !== 1 || !waiting.has(data.id)) return;
    waiting.get(data.id)(data.done === true);
    waiting.delete(data.id);
  });

  const copy = async (what) => {
    if (!(await ask({ kind: 'copy', ...what }))) throw new DOMException('It was not copied.', 'NotAllowedError');
  };
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: {
      writeText: (text) => copy({ text: String(text) }),
      write: async ([item]) => {
        const isPicture = item.types.includes('image/png');
        const part = await item.getType(isPicture ? 'image/png' : 'text/plain');
        return copy(isPicture ? { picture: await part.arrayBuffer() } : { text: await part.text() });
      },
    },
  });

  // What a page saves it offers as a link to something in its memory, which often stands nowhere in
  // the page and is let go of at once. The policy lets nobody read such an address.
  const made = new Map();
  const { createObjectURL, revokeObjectURL } = URL;
  URL.createObjectURL = (thing) => {
    const address = createObjectURL.call(URL, thing);
    if (thing instanceof Blob) made.set(address, thing);
    return address;
  };
  URL.revokeObjectURL = (address) => {
    made.delete(String(address));
    revokeObjectURL.call(URL, address);
  };
  const written = (address) => {
    const [, inBase64, body] = /^data:[^,]*?(;base64)?,(.*)$/is.exec(address) || [];
    if (body === undefined) return null;
    // Not `decodeURIComponent`, which breaks off at "50% off" and at bytes that are no text.
    const plain = body.replace(/%([0-9a-f]{2})/gi, (_, byte) => String.fromCharCode(parseInt(byte, 16)));
    return new Blob([Uint8Array.from(inBase64 ? atob(plain) : plain, (each) => each.charCodeAt(0))]);
  };
  const addressOf = (link) => link.getAttribute('href') ?? link.getAttribute('xlink:href') ?? '';
  /** Whether the link was one for the app, which now has what it needs to open it or to save the file. */
  const handOver = (link) => {
    const address = addressOf(link);
    if (/^\s*(https?:|tel:|mailto:|\/\/)/i.test(address)) {
      say({ kind: 'go', address });
      return true;
    }
    const file = link.hasAttribute('download') && (made.get(link.href) || written(link.href));
    if (!file) return false;
    void file.arrayBuffer().then((bytes) => say({ kind: 'file', name: link.download, bytes }));
    return true;
  };
  for (const name of ['click', 'dispatchEvent']) {
    const own = HTMLAnchorElement.prototype[name];
    HTMLAnchorElement.prototype[name] = function (event) {
      const isClick = name === 'click' || event?.type === 'click';
      return (isClick && !this.isConnected && handOver(this)) || own.call(this, event);
    };
  }

  const follow = (event) => {
    if (event.defaultPrevented) return; // the page has its own use for it
    const link = event.composedPath().find((each) => each.localName === 'a' || each.localName === 'area');
    if (!link) return;
    if (addressOf(link).startsWith('#')) show(link);
    else if (handOver(link)) event.preventDefault();
  };
  // Added anew each time, so that it comes after everything that the page does with a click. A page that
  // stops the click on its way would still lose its frame to the link.
  const { stopPropagation, stopImmediatePropagation } = Event.prototype;
  addEventListener('click', (event) => {
    removeEventListener('click', follow);
    addEventListener('click', follow, { once: true });
    for (const stop of [stopPropagation, stopImmediatePropagation]) {
      event[stop.name] = () => {
        stop.call(event);
        queueMicrotask(() => follow(event));
      };
    }
  }, true);

  // --- Paper -------------------------------------------------------------------------------------

  // Only the frame can print the page by itself. From the app outside, its buttons would come along.
  addEventListener('message', ({ source, data }) => {
    if (source === app && data?.dobby === 1 && data.kind === 'print') print();
  });

  // --- Height ------------------------------------------------------------------------------------

  // On a phone the frame is as high as the page, so that one finger moves both. A page that is made
  // for a window has no such height: however high the frame is made, it wants more, or it puts a dialog
  // or a bar where nobody looks.
  let wanted = 0;
  let missed = 0;
  const measure = () => {
    if (missed > 2) return;
    const { scrollHeight } = document.documentElement;
    const own = Math.ceil(document.documentElement.getBoundingClientRect().height);
    const height = scrollHeight > innerHeight ? scrollHeight : own;
    if (height !== wanted) say({ kind: 'height', height });
    wanted = height;
  };
  const needsWindow = () => [...document.querySelectorAll('*')].some((each) =>
    each.localName === 'dialog' || getComputedStyle(each).position === 'fixed');
  /** A link to a place in such a page finds nothing to scroll, and the browser moves the app only when asked. */
  const show = (link) => {
    if (innerHeight !== wanted) return;
    // The browser finds the place first.
    setTimeout(() => (addressOf(link) === '#' ? document.documentElement : document.querySelector(':target'))?.scrollIntoView());
  };
  addEventListener('DOMContentLoaded', () => {
    if (needsWindow()) return;
    addEventListener('resize', () => {
      if (innerHeight === wanted) missed = document.documentElement.scrollHeight > innerHeight ? missed + 1 : 0;
      if (missed === 3) say({ kind: 'height', height: null });
      measure();
    });
    const watch = new ResizeObserver(measure);
    watch.observe(document.documentElement);
    if (document.body) watch.observe(document.body);
  });

  // --- What a part is called ----------------------------------------------------------------------

  const KINDS = {
    button: 'button', a: 'link', select: 'list', textarea: 'field', img: 'picture', svg: 'drawing',
    canvas: 'drawing', video: 'video', audio: 'sound', h1: 'heading', h2: 'heading', h3: 'heading',
    h4: 'heading', legend: 'question', label: 'answer', table: 'table', td: 'cell', th: 'cell',
    li: 'line', p: 'paragraph', summary: 'heading',
  };
  const FIELDS = { radio: 'answer', checkbox: 'answer', range: 'slider', button: 'button',
    submit: 'button', reset: 'button' };
  const WHOLE = `button, a, input, select, textarea, label, legend, summary, img, svg, canvas, video,
    audio, h1, h2, h3, h4, h5, h6, p, li, td, th, [role=button]`;

  const kindOf = (element) => (element.localName === 'input' ? FIELDS[element.type] || 'field'
    : element.getAttribute('role') === 'button' ? 'button' : KINDS[element.localName] || 'part');
  const nameOf = (element) => {
    const labels = [...(element.labels || [])].map((label) => label.textContent).join(' ');
    const own = element.localName === 'select' ? '' : element.innerText;
    const pressed = kindOf(element) === 'button' ? element.value : '';
    return short(element.getAttribute('aria-label') || labels || own || pressed || element.alt ||
      element.placeholder || element.title, 80);
  };
  const wordsOf = (element) => {
    const name = nameOf(element);
    const words = name ? `the “${name}” ${kindOf(element)}` : `a ${kindOf(element)}`;
    const question = element.closest('[data-question]');
    const about = question && question !== element && question.querySelector('legend, h2, h3, h4, p');
    return about && about !== element ? `${words}, in “${short(about.textContent, 80)}”` : words;
  };
  const selectorOf = (element) => {
    if (element.id && document.querySelectorAll('#' + CSS.escape(element.id)).length === 1) {
      return '#' + CSS.escape(element.id);
    }
    const parent = element.parentElement;
    if (!parent) return element.localName;
    const place = [...parent.children].indexOf(element) + 1;
    return `${selectorOf(parent)} > ${element.localName}:nth-child(${place})`;
  };

  // --- What a person did before they pointed -----------------------------------------------------

  const steps = [];
  const did = (step) => {
    steps.push(short(step, 200));
    if (steps.length > 20) steps.shift();
  };
  addEventListener('change', (event) => {
    const field = event.target;
    if (!event.isTrusted || !(field instanceof Element) || field.type === 'password') return;
    if (field.type === 'radio') did(`Chose “${nameOf(field)}”`);
    else if (field.type === 'checkbox') did(`${field.checked ? 'Ticked' : 'Unticked'} “${nameOf(field)}”`);
    else if (field.localName === 'select') did(`Chose “${short(field.selectedOptions[0]?.text, 80)}” in “${nameOf(field)}”`);
    else if (field.type !== 'file') did(`Set “${nameOf(field)}” to “${short(field.value, 80)}”`);
  }, true);
  addEventListener('click', (event) => {
    if (!event.isTrusted || on || !(event.target instanceof Element)) return;
    const pressed = event.target.closest('button, a, summary, [role=button], input[type=submit]');
    if (pressed) did(`Pressed “${nameOf(pressed)}”`);
  }, true);

  // --- Pointing ----------------------------------------------------------------------------------

  let on = false;
  let pins = [];
  let over = null;
  let drawing = false;
  const layer = document.createElement('dobby-pins');
  layer.setAttribute('aria-hidden', 'true');
  const inside = layer.attachShadow({ mode: 'open' });
  const BLUE = '#1f4fd8';
  const box = 'position:fixed;box-sizing:border-box;pointer-events:none;border-radius:4px;';

  const place = (element, style, near, words) => {
    const at = element.getBoundingClientRect();
    const mark = document.createElement('div');
    mark.style.cssText = `${box}${style}left:${at.left - near}px;top:${at.top - near}px;` +
      `width:${at.width + 2 * near}px;height:${at.height + 2 * near}px`;
    if (words) {
      const label = document.createElement('span');
      label.textContent = words;
      label.style.cssText = `position:absolute;top:-3px;left:-3px;min-width:22px;padding:2px 5px;
        box-sizing:border-box;background:${BLUE};color:#fff;font:700 13px/18px sans-serif;
        text-align:center;border-radius:4px 0 4px 0`;
      mark.append(label);
    }
    return mark;
  };
  const found = (selector) => {
    try {
      return document.querySelector(selector);
    } catch {
      return null;
    }
  };
  const draw = () => {
    if (!on && !pins.length) {
      drawing = false;
      layer.remove();
      return;
    }
    // Whatever covers the page, such as a dialog, has to be under the marks.
    const front = [...document.querySelectorAll('dialog:modal')].at(-1) || document.documentElement;
    if (layer.parentNode !== front) front.append(layer);
    layer.style.cssText = `all:initial!important;position:fixed!important;inset:0!important;` +
      `z-index:2147483647!important;pointer-events:${on ? 'auto' : 'none'}!important;` +
      `cursor:crosshair!important`;
    const marks = pins.flatMap((selector, index) => {
      const element = found(selector);
      if (!element) return [];
      const mark = place(element, `border:3px solid ${BLUE};`, 5, pins.length > 1 ? index + 1 : '');
      mark.dataset.pin = selector;
      return [mark];
    });
    if (on && over?.isConnected) marks.push(place(over, `border:2px dashed ${BLUE};`, 3));
    const now = marks.map((mark) => mark.outerHTML).join('');
    if (inside.innerHTML !== now) inside.innerHTML = now;
    requestAnimationFrame(draw);
  };
  addEventListener('beforeprint', () => layer.remove()); // it is drawn again with the next frame
  const partAt = (x, y) => {
    const under = document.elementsFromPoint(x, y).find((each) => each !== layer);
    if (!under || under === document.body || under === document.documentElement) return null;
    return under.closest(WHOLE) || under;
  };
  const point = (part) => {
    let element = part;
    while (element.parentElement && selectorOf(element).length > 1000) element = element.parentElement;
    const message = { selector: selectorOf(element), words: short(wordsOf(element), 500) };
    // The last steps matter most, and the whole message has to stay under 4,000 characters.
    const last = [...steps];
    while (JSON.stringify([message, last]).length > 3800) last.shift();
    say({ kind: 'pointed', ...message, steps: last });
  };

  addEventListener('message', (event) => {
    if (event.source !== parent || event.data?.dobby !== 1 || event.data.kind !== 'point') return;
    on = event.data.on === true;
    over = null;
    const wanted = Array.isArray(event.data.pins) ? event.data.pins : [];
    pins = wanted.filter((each) => typeof each === 'string').slice(0, 20);
    if (!drawing && (on || pins.length)) {
      drawing = true;
      draw();
    }
  });
  layer.addEventListener('pointermove', (event) => { over = partAt(event.clientX, event.clientY); });
  layer.addEventListener('click', (event) => {
    event.stopPropagation();
    const part = partAt(event.clientX, event.clientY);
    if (part) point(part);
  });
  addEventListener('focusin', (event) => {
    if (on && event.target instanceof Element) over = event.target;
  }, true);
  addEventListener('keydown', (event) => {
    if (on && (event.key === 'Enter' || event.key === ' ') && event.target !== document.body) {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (event.target instanceof Element) point(event.target);
    }
    if (on && event.key === 'Escape') {
      event.preventDefault();
      event.stopImmediatePropagation();
      say({ kind: 'escape' });
    }
  }, true);
  // Outside of pointing, the page may have its own use for the key.
  addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || on || event.defaultPrevented) return;
    if (!document.querySelector('dialog[open], [popover]:popover-open')) say({ kind: 'escape' });
  });
})();
