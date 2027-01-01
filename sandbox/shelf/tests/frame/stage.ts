// A browser that shows the pages of tests/pages the way Dobby does: put together by `inline-libs`,
// in a sealed frame under the policy of the product, with the script of the preview in front.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { copyFileSync, cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import type { AddressInfo } from 'node:net';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { type BrowserContextOptions, chromium, type Frame, type Page } from 'playwright-core';
import { bundled } from '../../bundle.mjs';
import type { Dobby } from '../../page/main.ts';

declare global {
  interface Window {
    dobby: Dobby;
    messages: Message[];
    answers: boolean;
    /** What becomes of a file or something copied. Nothing is said as long as it is not set. */
    done?: boolean;
  }
}
export interface Message {
  kind: string;
  [more: string]: unknown;
}

const SHELF = fileURLToPath(new URL('../../', import.meta.url));
const DOBBY = fileURLToPath(new URL('../../../../backend/dobby/', import.meta.url));

const python = (code: string, ...more: string[]) =>
  execFileSync('python3', ['-c', code, ...more], { encoding: 'utf8' });
const POLICY = `import json, runpy, sys
policy = runpy.run_path(sys.argv[1])
print(json.dumps([policy["FRAME"], policy["policy"](sys.argv[2])]))`;

/** What the app does around the frame: it keeps the messages, may show a claim itself, and says what it did. */
const around = (name: string, frame: string) => `<!doctype html><title>Dobby</title>
<style>body{margin:0}iframe{display:block;width:100vw;height:100vh;border:0}</style>
<iframe sandbox="${frame}" src="/x/${name}.html"></iframe><script>
window.messages = [];
addEventListener('message', ({ data, source }) => {
  const sized = Object.entries(data).map(([key, value]) =>
    [key, value instanceof ArrayBuffer ? new TextDecoder('latin1').decode(value) : value]);
  messages.push(Object.fromEntries(sized));
  if (window.answers && data.kind === 'claim') source.postMessage({ dobby: 1, kind: 'claim' }, '*');
  if (window.done !== undefined && (data.kind === 'copy' || data.kind === 'file')) {
    source.postMessage({ dobby: 1, kind: data.kind, id: data.id, done: window.done }, '*');
  }
});
</script>`;

/** The script of a page that works something out. */
export const calc = (body: string) => `<script>function calc(now, data) { ${body} }</script>`;

interface Made {
  /** What stands after `main`. */
  more?: string;
  lang?: string;
  data?: Record<string, unknown>;
  width?: number;
  /** Attributes of `main`. */
  as?: string;
}

export async function stage() {
  const folder = mkdtempSync(join(tmpdir(), 'shelf-pages-'));
  const pages = join(folder, 'pages');
  mkdirSync(join(folder, 'bin'));
  mkdirSync(join(folder, 'shelf'));
  cpSync(join(SHELF, 'tests', 'pages'), pages, { recursive: true });
  copyFileSync(join(SHELF, 'inline-libs'), join(folder, 'bin', 'inline-libs'));
  const listed = JSON.parse(readFileSync(join(SHELF, 'libraries.json'), 'utf8'));
  writeFileSync(join(folder, 'shelf', 'libraries.json'), JSON.stringify(listed));
  for (const library of listed) {
    if (library.ours) writeFileSync(join(folder, 'shelf', library.file), await bundled(library));
  }
  const put = (name: string) =>
    execFileSync('python3', [join(folder, 'bin', 'inline-libs'), join(pages, `${name}.html`)]);

  const preview = readFileSync(join(DOBBY, 'deliverables', 'preview.js'), 'utf8');
  let policy = '';
  let frameRights = '';
  const server = createServer(({ url = '' }, response) => {
    const name = url.replace(/^\/(x\/)?/, '').replace(/\.html$/, '');
    response.setHeader('Content-Type', 'text/html; charset=utf-8');
    if (!url.startsWith('/x/')) return response.end(around(name, frameRights));
    response.setHeader('Content-Security-Policy', policy);
    const page = readFileSync(join(pages, `${name}.html`), 'utf8');
    return response.end(page.replace(/<!doctype html>/, (start) => `${start}<script>${preview}</script>`));
  });
  await new Promise<void>((ready) => server.listen(0, '127.0.0.1', ready));
  const own = `http://127.0.0.1:${(server.address() as AddressInfo).port}/`;
  [frameRights, policy] = JSON.parse(python(POLICY, join(DOBBY, 'core', 'preview_policy.py'), `${own}x/`));
  const browser = await chromium.launch();

  /** What a page must never do, whatever is tried on it. */
  const watched = async (options: BrowserContextOptions) => {
    const context = await browser.newContext(options);
    const page = await context.newPage();
    const wrong: string[] = [];
    page.on('pageerror', (error) => wrong.push(error.message));
    page.on('request', (request) => {
      if (/^(https?|wss?):/.test(request.url()) && !request.url().startsWith(own)) {
        wrong.push(`asks for ${request.url()}`);
      }
    });
    return { page, wrong };
  };

  const made = {
    /** Adds a page that is made in a test. */
    write: (name: string, text: string) => writeFileSync(join(pages, `${name}.html`), text),
    writeRecord: (name: string, data: unknown) => writeFileSync(join(pages, name), JSON.stringify(data)),

    /** Opens a page with this in `main`. */
    async open(main: string, { more = '', lang = 'en', data = {}, width = 1280, as = '' }: Made = {}) {
      const records = Object.entries(data).map(([name, record]) => {
        made.writeRecord(`${name}.json`, record);
        return `<!-- record ${name}.json as ${name} -->`;
      });
      made.write('made', `<!doctype html><html lang="${lang}"><meta charset="utf-8"><title>Made</title>
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <link rel="stylesheet" href="shelf/dobby.css"><script src="shelf/dobby.js"></script>
        <main ${as}>${main}</main>${records.join('')}${more}</html>`);
      const opened = await made.framed('made', { viewport: { width, height: 900 } });
      const { frame, page, wrong } = opened;
      return {
        ...opened,
        faults: () => frame.evaluate(() => window.dobby.faults),
        markdown: () => frame.evaluate(() => window.dobby.markdown()),
        async end() {
          assert.deepEqual(wrong, []);
          await page.context().close();
        },
      };
    },

    async framed(name: string, options: BrowserContextOptions = {}) {
      put(name);
      const { page, wrong } = await watched({ viewport: { width: 1280, height: 900 }, ...options });
      await page.goto(own + name);
      const frame = page.frames()[1] as Frame;
      await frame.waitForFunction(() => document.readyState === 'complete');
      /** The messages of one kind, once `count` of them have come. */
      const messages = async (kind: string, count: number): Promise<Message[]> => {
        const of = (wanted: string) => window.messages.filter((each) => each.kind === wanted);
        if (count) {
          await page.waitForFunction(([wanted, most]) =>
            window.messages.filter((each) => each.kind === wanted).length >= Number(most), [kind, count]);
        }
        return page.evaluate(of, kind);
      };
      return { page, frame, wrong, messages };
    },
    async fromDisk(name: string, options: BrowserContextOptions = {}): Promise<{ page: Page; wrong: string[] }> {
      put(name);
      const opened = await watched({ viewport: { width: 1280, height: 900 }, ...options });
      await opened.page.goto(pathToFileURL(join(pages, `${name}.html`)).href);
      return opened;
    },
    async end() {
      await browser.close();
      server.close();
      rmSync(folder, { recursive: true });
    },
  };
  return made;
}

export type Stage = Awaited<ReturnType<typeof stage>>;
