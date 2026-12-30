// Runs in a page that is being tried. It finds what a person can operate, and tells whether the
// page is any different afterwards. `watch` has to be there before the page's own scripts.
(() => {
  if (window.__trying) return;
  const effects = {};
  const count = (name) => { effects[name] = (effects[name] || 0) + 1; };
  // What a control can do without a trace in the page.
  const wrap = (owner, name, instead) => {
    const real = owner && owner[name];
    if (typeof real !== 'function') return;
    try {
      owner[name] = function (...args) {
        count(name);
        return instead ? undefined : real.apply(this, args);
      };
    } catch { /* it cannot be replaced, so it is not counted */ }
  };
  wrap(window, 'print', true);
  wrap(window, 'open', true);
  wrap(window.HTMLMediaElement && HTMLMediaElement.prototype, 'play');
  wrap(window.HTMLMediaElement && HTMLMediaElement.prototype, 'pause');
  wrap(window.AudioScheduledSourceNode && AudioScheduledSourceNode.prototype, 'start');
  wrap(window.SpeechSynthesis && SpeechSynthesis.prototype, 'speak');
  wrap(window.Clipboard && Clipboard.prototype, 'writeText');
  wrap(window.Clipboard && Clipboard.prototype, 'write');
  wrap(window.Element && Element.prototype, 'requestFullscreen', true);
  wrap(window.Storage && Storage.prototype, 'setItem');
  wrap(document, 'execCommand');
  const click = HTMLAnchorElement.prototype.click;
  HTMLAnchorElement.prototype.click = function () {
    if (this.hasAttribute('download')) count('download');
    return click.call(this);
  };
  addEventListener('click', (event) => {
    if (event.target instanceof Element && event.target.closest('a[download]')) count('download');
  }, true);

  // What may change the page although nobody touches it.
  let planned = 0;
  let clocks = 0;
  for (const name of ['setInterval', 'setTimeout', 'requestAnimationFrame']) {
    const real = window[name];
    window[name] = function (...args) {
      planned++;
      if (name === 'setInterval') clocks++;
      return real.apply(window, args);
    };
  }

  const OPERATED = `button, summary, select, textarea, a[href], input:not([type=hidden]),
    [contenteditable=""], [contenteditable=true], [onclick], [tabindex="0"], [role=button],
    [role=tab], [role=checkbox], [role=radio], [role=switch], [role=slider], [role=menuitem],
    [role=option], [role=link], [role=spinbutton]`;

  const seen = (element) => {
    const box = element.getBoundingClientRect();
    // Placed to the left of the page or above it, it cannot even be scrolled to.
    const reachable = box.right + scrollX > 0 && box.bottom + scrollY > 0;
    return reachable && box.width > 1 && box.height > 1 &&
      element.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  };
  const pathTo = (element) => {
    if (element.id && document.querySelectorAll('#' + CSS.escape(element.id)).length === 1) {
      return '#' + CSS.escape(element.id);
    }
    const parent = element.parentElement;
    if (!parent) return element.localName;
    const place = [...parent.children].indexOf(element) + 1;
    return `${pathTo(parent)} > ${element.localName}:nth-child(${place})`;
  };
  const short = (words) => (words || '').replace(/\s+/g, ' ').trim().slice(0, 80);
  const nameOf = (element) => {
    const by = (element.getAttribute('aria-labelledby') || '').split(' ').filter(Boolean)
      .map((id) => document.getElementById(id)?.textContent || '').join(' ');
    const labels = [...(element.labels || [])].map((label) => label.textContent).join(' ');
    const own = element.localName === 'select' ? '' : element.innerText;
    const pressed = ['button', 'submit', 'reset'].includes(element.type) ? element.value : '';
    return short(element.getAttribute('aria-label')) || short(by) || short(labels) || short(own) ||
      short(pressed) || short(element.placeholder) || short(element.title) ||
      short(element.name) || element.localName;
  };

  // An element keeps its number when its name changes, as that of a slider with its value does.
  const numbers = new WeakMap();
  let last = Date.now() * 1000; // so that they differ after the page has loaded again
  const numberOf = (element) => {
    if (!numbers.has(element)) numbers.set(element, ++last);
    return numbers.get(element);
  };

  const controls = () => {
    const found = [];
    const front = [...document.querySelectorAll('dialog:modal, [aria-modal=true]')].findLast(seen);
    for (const element of document.querySelectorAll(OPERATED)) {
      const role = element.getAttribute('role') || '';
      const native = element.matches('button, summary, select, textarea, a, input');
      // Something that only holds controls, or a label, passes a click on to them.
      if (!native && !role && (element.matches('label, body') || element.querySelector(OPERATED))) {
        continue;
      }
      // A drawn tick box is often its label, over an input that nobody sees.
      const label = [...(element.labels || [])].find(seen);
      const shown = seen(element);
      found.push({
        number: numberOf(element),
        selector: pathTo(element),
        press: shown || !label ? '' : pathTo(label),
        name: nameOf(element),
        tag: element.localName,
        type: (element.localName === 'input' ? element.type : '') || role,
        editable: element.isContentEditable,
        href: element.localName === 'a' ? element.href : '',
        download: element.hasAttribute('download'),
        here: element.localName !== 'a' || /^(#|javascript:|blob:|data:|$)/.test(
          element.getAttribute('href') || ''),
        usable: (shown || Boolean(label)) && (!front || front.contains(element)) && !element.matches(':disabled') &&
          element.getAttribute('aria-disabled') !== 'true' && !element.closest('[inert]'),
      });
    }
    return found;
  };

  // --- Whether anything is different -------------------------------------------------------------

  const hash = (words) => {
    let value = 5381;
    for (let at = 0; at < words.length; at++) value = (value * 33 + words.charCodeAt(at)) | 0;
    return value;
  };
  const LIVE = ['value', 'checked', 'open', 'selectedIndex', 'paused'];
  const stateOf = (element) => {
    const told = [element.localName, element.scrollTop, element.scrollLeft];
    for (const { name, value } of element.attributes) told.push(name, value);
    for (const child of element.childNodes) {
      told.push(child.nodeType === Node.ELEMENT_NODE ? numberOf(child) : child.data);
    }
    for (const name of LIVE) if (name in element) told.push(element[name]);
    if (element.localName === 'canvas') {
      try { told.push(element.toDataURL('image/png')); } catch { /* it shows somebody else's picture */ }
    }
    return hash(told.join('|'));
  };
  const state = () => {
    const now = new Map([['place', location.href], ['title', document.title],
      ['scroll', `${scrollX},${scrollY}`]]);
    for (const [name, times] of Object.entries(effects)) now.set(name, times);
    for (const element of document.querySelectorAll('*')) now.set(element, stateOf(element));
    return now;
  };
  // A part that comes or goes also changes the one that holds it, so only what stays is compared.
  const differing = (now) => [...now].filter(([part, how]) => (
    typeof part === 'string' ? before.get(part) !== how : before.has(part) && before.get(part) !== how
  )).map(([part]) => part);

  let before = null;
  let seenPlanned = 0;
  let seenClocks = 0;
  const restless = new Set(); // parts that change by themselves
  const mark = () => { before = state(); };
  // A page without a mark has loaded again since.
  const changed = () => !before || differing(state()).some((part) => !restless.has(part));
  const leaveOut = () => { if (before) differing(state()).forEach((part) => restless.add(part)); };
  // How long to watch for such parts: a clock may move only once a second.
  const unrest = () => {
    const time = clocks > seenClocks || (planned && !seenPlanned) ? 1100
      : planned > seenPlanned ? 100 : 0;
    [seenPlanned, seenClocks] = [planned, clocks];
    return time;
  };

  Object.defineProperty(window, '__trying', { value: { controls, mark, changed, leaveOut, unrest } });
})();
