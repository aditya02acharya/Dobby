import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { bundled } from '../../bundle.mjs';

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
