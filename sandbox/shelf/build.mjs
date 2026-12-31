// Makes the shelf while the image is built: `node build.mjs libraries.json <folder>`.
//
// Each file becomes one block that can stand inside a page: with its licence, with its fonts and
// pictures inside, and without anything that would end the block early. The hash of every block is
// in libraries.json, and the build stops when one differs. Reviewers leave out exactly these
// blocks, so after a change the list in the backend (dobby/deliverables/libraries.py) changes too.
// Dobby's own two blocks are made by bundle.mjs from the files in page/.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { copyFileSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { bundled } from './bundle.mjs';

const [listFile, target] = process.argv.slice(2);
const libraries = JSON.parse(readFileSync(listFile, 'utf8'));
const work = mkdtempSync(join(tmpdir(), 'shelf-'));
process.on('exit', () => rmSync(work, { recursive: true }));
const folders = new Map();

function unpacked({ package: name, version, integrity }) {
  const id = `${name}@${version}`;
  if (folders.has(id)) return folders.get(id);
  const folder = mkdtempSync(join(work, 'package-'));
  const [packed] = Object.values(JSON.parse(
    execFileSync('npm', ['pack', '--json', id], { cwd: work, encoding: 'utf8' })));
  const archive = join(work, packed.filename);
  const found = `sha512-${createHash('sha512').update(readFileSync(archive)).digest('base64')}`;
  if (found !== integrity) throw new Error(`${id} is not the package that was chosen: ${found}`);
  execFileSync('tar', ['-xzf', archive, '-C', folder, '--strip-components=1']);
  folders.set(id, folder);
  return folder;
}

/** Fonts in the one format that every browser of today reads, inside the style sheet. */
function withFonts(css, folder) {
  return css
    .replace(/,url\([^)]+\.(?:woff|ttf)\) format\("[^"]+"\)/g, '')
    .replace(/url\((?!data:)([^)]+\.woff2)\)/g, (_, file) =>
      `url(data:font/woff2;base64,${readFileSync(join(folder, file)).toString('base64')})`);
}

/** A library as its makers published it, with its licence. */
function published(library) {
  const folder = unpacked(library);
  const source = join(folder, library.from);
  let code = readFileSync(source, 'utf8').replace(/^\s*\/\/# sourceMappingURL=.*$/gm, '').trim();
  if (library.file.endsWith('.css')) code = withFonts(code, dirname(source));
  const licence = readFileSync(join(folder, library.licence), 'utf8').trim();
  return `/*! ${library.name} ${library.version}\n\n${licence}\n*/\n${code}`;
}

async function block(library) {
  const whole = library.ours ? await bundled(library) : published(library);
  if (/<\/(script|style)/i.test(whole)) throw new Error(`${library.file} would end its own block.`);
  if (/url\((?!["']?data:)/i.test(library.file.endsWith('.css') ? whole : '')) {
    throw new Error(`${library.file} still loads something.`);
  }
  return whole;
}

mkdirSync(target, { recursive: true });
const wrong = [];
for (const library of libraries) {
  const text = await block(library);
  const hash = createHash('sha256').update(text).digest('hex');
  if (hash !== library.sha256) wrong.push(`${library.file}: ${hash}`);
  writeFileSync(join(target, library.file), text);
}
if (wrong.length) throw new Error(`These differ from libraries.json:\n${wrong.join('\n')}`);
writeFileSync(join(target, 'libraries.json'), JSON.stringify(libraries));
// inline-libs names the words that a page in another language has to bring.
copyFileSync(new URL('page/phrases.json', import.meta.url), join(target, 'phrases.json'));
