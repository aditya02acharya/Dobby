// Makes one of Dobby's own two blocks, `dobby.js` or `dobby.css`, from the files in page/. The
// result has to be the same on every machine, so the bundler is the one that needs no binary.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { build } from 'esbuild-wasm';

const FONTS = ['rosario', 'faustina'];
/** @param {string} path */
const own = (path) => fileURLToPath(new URL(path, import.meta.url));

/** The block for an entry of libraries.json that has `ours`: where it begins.
 *  @param {{ file: string, name: string, version: string, ours: string }} library */
export async function bundled({ file, name, version, ours }) {
  const isStyle = file.endsWith('.css');
  const { outputFiles } = await build({
    absWorkingDir: own('.'),
    entryPoints: [ours],
    bundle: true,
    minify: true,
    write: false,
    charset: 'utf8',
    format: isStyle ? undefined : 'iife',
    target: isStyle ? undefined : 'es2022',
    loader: { '.woff2': 'dataurl' },
    logLevel: 'error',
  });
  const licences = isStyle ? FONTS.map((font) => licenceOf(font)) : [];
  return `/*! ${[`${name} ${version}`, ...licences].join('\n\n')}\n*/\n${outputFiles[0]?.text.trim()}`;
}

/** @param {string} font */
const licenceOf = (font) =>
  readFileSync(own(`node_modules/@fontsource-variable/${font}/LICENSE`), 'utf8').trim();
