import assert from 'node:assert/strict';
import { test } from 'node:test';
import { fromAddress } from '../../page/address.ts';
import { lastStep, number, placesFor, placesOf, stepped } from '../../page/numbers.ts';
import phrases from '../../page/phrases.json' with { type: 'json' };
import { holds, unknownIn } from '../../page/rules.ts';

test('a rule holds when each of its conditions does', () => {
  const values = { late: true, best: 'lauvas', left: 0 };
  assert.equal(holds('late', values), true);
  assert.equal(holds('!late', values), false);
  assert.equal(holds('left', values), false);
  assert.equal(holds('best=lauvas late', values), true);
  assert.equal(holds('!best=lauvas', values), false);
  assert.equal(holds('best=lauvas !late', values), false);
  assert.equal(holds('left=0', values), true);
  assert.equal(holds('größe', { größe: true }), true);
});

test('a rule that cannot be read, and one about a value that nothing gives', () => {
  assert.throws(() => holds('rate > 5', {}), /is not a rule/);
  assert.deepEqual(unknownIn('best=a !late', { late: false }), ['best']);
});

test('figures as people write them', () => {
  assert.equal(number(17290.4, 0, 'en'), '17,290');
  assert.equal(number(-3.456, 1, 'en'), '−3.5');
  assert.equal(number(-0.2, 0, 'en'), '0');
  assert.equal(number(1234.5, 1, 'de'), '1.234,5');
  assert.equal(number('19:30', 0, 'en'), '19:30');
  assert.equal(stepped(4.2000000001, 0.1), 4.2);
  assert.equal(stepped(5.9, 2, 1), 5);
  assert.equal(stepped(0.31, 0.1), 0.3);
  assert.equal(stepped(0.00000032, 0.0000001), 0.0000003);
  assert.equal(stepped(lastStep(0.1, 0.8, 0.1), 0.1, 0.1), 0.8);
  assert.equal(lastStep(1, 10, 2), 9);
});

test('an axis says no value twice, and a small figure is not rounded to nothing', () => {
  assert.equal(placesOf([0, 2.5, 5]), 1);
  assert.equal(placesOf([0, 0.25]), 2);
  assert.equal(placesOf([0, 20_000]), 0);
  assert.deepEqual([0.02, 0.5, 9, 50, 17_000].map(placesFor), [3, 2, 1, 0, 0]);
});

test('the address of a page gives values, or nothing', () => {
  assert.deepEqual(fromAddress(`#${encodeURIComponent('{"rate":4.5}')}`), { rate: 4.5 });
  for (const hash of ['', '#places', '#5', '#%', '#null', '#[1]']) assert.deepEqual(fromAddress(hash), {});
});

test('every phrase is there in every language, with its place for a number', () => {
  const languages = Object.keys(phrases.Close);
  assert.deepEqual(languages, ['ar', 'de', 'es', 'fr', 'it', 'nl', 'pl', 'pt']);
  for (const [phrase, words] of Object.entries(phrases)) {
    assert.deepEqual(Object.keys(words), languages, phrase);
    for (const each of Object.values(words)) {
      assert.equal(each.split('#').length, phrase.split('#').length, `${phrase}: ${each}`);
    }
  }
});
