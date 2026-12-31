import assert from 'node:assert/strict';
import { test } from 'node:test';
import { State } from '../../page/state.ts';

const shop = () => {
  const state = new State(({ hour }) => ({ place: Number(hour) > 21 ? 'bar' : 'kitchen', late: Number(hour) > 21 }));
  state.picks.add('place');
  state.begin({ hour: 19 }, {});
  state.work();
  return state;
};

test('calc follows from the fields, and what a person picked wins over it', () => {
  const state = shop();
  assert.deepEqual({ ...state.values() }, { place: 'kitchen', late: false, hour: 19 });
  state.set({ place: 'bakery' });
  state.work();
  assert.equal(state.values().place, 'bakery');
});

test('another value forgets what was only picked, because its answer may be another one', () => {
  const state = shop();
  state.set({ place: 'bakery' });
  state.set({ hour: 22 });
  state.work();
  assert.deepEqual({ ...state.values() }, { place: 'bar', late: true, hour: 22 });
});

test('null goes back to what calc says', () => {
  const state = shop();
  state.set({ place: 'bakery' });
  state.set({ place: null });
  state.work();
  assert.equal(state.values().place, 'kitchen');
});

test('null gives a field its first value back, as a guess', () => {
  const state = shop();
  state.set({ hour: 22 });
  state.set({ hour: null });
  assert.equal(state.values().hour, 19);
  assert.equal(state.changed.size, 0);
});

test('a page has no values but its own', () => {
  assert.deepEqual(['constructor', 'toString', '__proto__'].map((name) => shop().values()[name]), [undefined, undefined, undefined]);
});

test('what a person set is no guess any more, and is there the next time', () => {
  const state = shop();
  assert.deepEqual(state.kept(), {});
  state.set({ hour: 20 });
  assert.deepEqual([...state.changed], ['hour']);
  const next = new State(() => ({}));
  next.begin({ hour: 19, guests: 4 }, state.kept());
  assert.deepEqual({ ...next.values() }, { hour: 20, guests: 4 });
  assert.equal(next.changed.has('hour'), true);
});

test('trying a value changes nothing', () => {
  const state = shop();
  assert.equal(state.withOthers({ hour: 23 }).late, true);
  assert.equal(state.values().late, false);
});
