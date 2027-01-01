import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { bundled } from '../../bundle.mjs';

const PREFIX = 'dobby-';

const libraries: { file: string; name: string; version: string; ours: string; sha256: string }[] = JSON.parse(
  readFileSync(new URL('../../libraries.json', import.meta.url), 'utf8'));

for (const library of libraries.filter(({ ours }) => ours)) {
  test(`${library.file} is the one that reviewers know`, async () => {
    const text = await bundled(library);
    assert.doesNotMatch(text, /<\/(script|style)/i);
    assert.equal(
      createHash('sha256').update(text).digest('hex'), library.sha256,
      `${library.file} has changed. Its new hash belongs into libraries.json and into ` +
        'backend/dobby/deliverables/libraries.py.');
  });
}

test('every class of the shelf has its prefix, so that none can meet a class of a page', async () => {
  const styles = libraries.find(({ file }) => file === 'dobby.css');
  assert.ok(styles);
  const css = (await bundled(styles)).replace(/\/\*.*?\*\/|url\([^)]*\)|"[^"]*"/gs, '');
  const classes = new Set([...css.matchAll(/\.([a-z_][\w-]*)/gi)].map(([, name = '']) => name));
  assert.ok(classes.size > 50);
  assert.deepEqual([...classes].filter((name) => !name.startsWith(PREFIX)), []);
});
