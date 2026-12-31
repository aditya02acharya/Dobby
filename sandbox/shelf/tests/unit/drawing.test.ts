import assert from 'node:assert/strict';
import { test } from 'node:test';
import { turns } from '../../page/across.ts';
import { rowsOf } from '../../page/links/rows.ts';
import { apart, middleOf, type Point, regionsView, streetsView } from '../../page/map/geometry.ts';
import { Room, wideOf } from '../../page/room.ts';
import { type Box, crosses, placeForSide, placesBeside } from '../../page/sides.ts';
import { scale, ticks } from '../../page/scales.ts';

test('round values on an axis', () => {
  assert.deepEqual(ticks([1, 9], 4), [2, 4, 6, 8]);
  assert.deepEqual(ticks([-0.3, 0.3], 6), [-0.3, -0.2, -0.1, 0, 0.1, 0.2, 0.3]);
  assert.deepEqual(ticks([5, 5]), []);
  assert.equal(scale([0, 10], 100, 0)(2.5), 75);
});

test('where the answer turns', () => {
  assert.deepEqual(turns([[0, 4], [2, -4], [4, -8], [6, 8]]), [{ at: 1, between: [0, 2] }, { at: 5, between: [4, 6] }]);
  assert.deepEqual(turns([[0, 4], [2, 0], [4, -8]]), [{ at: 2, between: [2, 2] }]);
  assert.deepEqual(turns([[0, -4], [2, 0], [4, 0], [6, 8]]), [{ at: 4, between: [4, 4] }]);
  assert.deepEqual(turns([[0, 1], [1, 2]]), []);
});

test('the words for a side of nought stand where it is so, clear of the line and of what is there', () => {
  const line = (...ys: number[]): Point[] => ys.map((y, index) => [index * 100, y]);
  const at = (points: Point[], below: 1 | -1, taken: Box[] = []) => {
    const place = placeForSide(points, 'Better than 60', below, 200, [40, 400], taken);
    return place && [place.x, place.anchor, place.rows.length];
  };
  const falling = line(100, 100, 100, 200, 300, 300);
  assert.deepEqual([at(falling, -1), at(falling, 1)], [[8, 'start', 1], [492, 'end', 1]]);
  assert.deepEqual(at(line(195, 170, 200, 200, 150, 100), -1), [492, 'end', 1]);
  assert.deepEqual(at(line(300, 300, 120, 120, 300, 300), -1), [250, 'middle', 1]);
  assert.deepEqual(at(line(300, 195, 190, 195, 300, 300), -1), [200, 'middle', 1], 'beyond a flat side');
  assert.equal(at(falling, -1, [[0, 0, 500, 200]]), undefined);
  assert.equal(at(line(195, 190, 195, 300, 300, 300), -1, []), undefined);
  assert.equal(at(line(300, 300, 300, 300, 300, 300), -1), undefined);
  assert.equal(crosses([[0, 0], [100, 100]], [40, 40, 60, 60]), true);
  assert.equal(crosses([[0, 0], [100, 100]], [40, 70, 60, 90]), false);
});

test('the words of a point stand where the line does not run, and inside of the chart', () => {
  const beside = (at: Point, line: Point[], taken: Box[] = []) => {
    const { all, clear } = placesBeside(at, '€1,284', line, [0, 0, 400, 300], taken);
    return [all.length, ...clear.map(({ anchor, box }) => `${anchor} ${box[1] < at[1] ? 'above' : 'below'}`)];
  };
  const rising: Point[] = [[0, 300], [400, 0]];
  assert.deepEqual(beside([100, 225], rising), [4, 'start below', 'end above']);
  assert.deepEqual(beside([300, 75], rising), [4, 'end above', 'start below']);
  assert.deepEqual(beside([100, 75], [[0, 0], [400, 300]]), [4, 'start above', 'end below']);
  assert.deepEqual(beside([0, 300], rising), [1]);
  assert.deepEqual(beside([100, 225], rising, [[110, 230, 200, 260]]), [4, 'end above']);
});

test('words keep clear of marks and of each other, and must-words always stand', () => {
  const room = new Room(400, 200);
  const line = [{ text: 'Nonna Berit' }];
  room.block(150, 100, 14);
  assert.equal(room.beside(150, 100, 14, line, false)?.anchor, 'start');
  assert.equal(room.beside(150, 100, 14, line, false)?.anchor, 'end');
  const full = new Room(60, 30);
  assert.equal(full.beside(30, 15, 14, line, false), null);
  assert.notEqual(full.beside(30, 15, 14, line, true), null);
});

test('without room for both lines, one of them stands', () => {
  const room = new Room(200, 30);
  const lines = [{ text: 'Castile' }, { text: '−8 %' }];
  assert.deepEqual(room.on(100, 15, lines, false)?.lines, [{ text: '−8 %' }]);
});

test('a map holds every place, and never shows what is not on record', () => {
  const places: Point[] = [[0, 0], [400, 300]];
  const { to } = streetsView(560, places, 520, 550);
  for (const place of places) {
    const [x, y] = to(place);
    assert.ok(x > 30 && x < 490 && y > 30 && y < 520, `${place} is drawn at ${x}, ${y}`);
  }
  const near = streetsView(560, places, 520, 550, [540, 540]);
  assert.ok(near.to([560, 560])[0] >= 519.9 && near.to([560, 560])[1] <= 0.1);
  assert.ok(near.size > streetsView(560, places, 520, 550).size);
  assert.equal(streetsView(560, [], 520, 560).size, 0.5);
});

test('on a narrow map too, no place is cut off, even one at the edge of the record', () => {
  for (const places of [[[-690, 160], [600, 170]], [[-719, -719], [719, 719]], [[700, 0]]] as Point[][]) {
    for (const [width, height] of [[390, 410], [320, 336], [1000, 560]] as const) {
      const { to } = streetsView(720, places, width, height);
      for (const [x, y] of places.map(to)) {
        const isInside = x >= 23.9 && y >= 23.9 && x <= width - 23.9 && y <= height - 23.9;
        assert.ok(isInside, `${places.join(' | ')} at ${width}: ${x}, ${y}`);
      }
    }
  }
});

test('words that must stand are not cut off, and leave the marks free, when their place is at the edge', () => {
  const room = new Room(390, 400);
  for (const [x, y] of [[366, 166], [334, 172], [234, 131]] as const) room.block(x, y, 15);
  for (let x = 200; x < 366; x += 10) room.block(x, 166, 5); // the way that leads there
  const [text, x, y, tall] = ['Car A first: old boatyard', 366, 166, 17];
  const placed = room.beside(x, y, 15, [{ text, weight: 700 }], true);
  assert.ok(placed);
  const wide = wideOf(text, 15);
  const left = placed.x - { start: 0, middle: wide / 2, end: wide }[placed.anchor];
  assert.ok(left >= 0 && left + wide <= 390, `from ${left}`);
  assert.ok(placed.y >= y + 15 || placed.y + tall <= y - 15, `at ${placed.y}`);
});

test('a region is drawn as wide as it is, away from the equator', () => {
  const square: Point[] = [[10, 59.5], [12, 59.5], [12, 60.5], [10, 60.5]];
  const { to } = regionsView([{ id: 'a', name: 'A', shape: [square] }], 300, 300);
  const [[left, low], [right, high]] = [to([10, 59.5]), to([12, 60.5])];
  assert.ok(Math.abs((right - left) - (low - high)) < 0.01); // two degrees across are one up at 60°
  assert.deepEqual(
    middleOf({ id: 'a', name: 'A', shape: [[[0, 0], [1, 0], [0, 1]], [[0, 0], [4, 0], [4, 2], [0, 2]]] }), [2, 1]);
});

test('two places on one spot can both be pressed', () => {
  const marks: { at: [number, number]; radius: number }[] =
    [{ at: [50, 50], radius: 15 }, { at: [50, 50], radius: 15 }];
  apart(marks);
  const [a, b] = marks.map(({ at }) => at) as [[number, number], [number, number]];
  assert.ok(Math.hypot(a[0] - b[0], a[1] - b[1]) >= 29.9);
});

test('what hangs together stands in rows, each below what it comes from', () => {
  const spots = rowsOf(['anna', 'ben', 'carl', 'dora', 'edith'], [
    { from: 'anna', to: 'ben', beside: true },
    { from: 'anna', with: 'ben', to: 'carl', beside: false },
    { from: 'anna', with: 'ben', to: 'dora', beside: false },
    { from: 'dora', to: 'edith', beside: false },
  ]);
  const row = (id: string) => spots.get(id)?.row;
  const across = (id: string) => spots.get(id)?.across ?? NaN;
  assert.deepEqual(['anna', 'ben', 'carl', 'dora', 'edith'].map(row), [0, 0, 1, 1, 2]);
  assert.ok(across('ben') - across('anna') >= 0.99 && across('dora') - across('carl') >= 0.99);
  assert.equal(across('edith'), across('dora'));
  assert.equal(Math.min(...[...spots.values()].map((spot) => spot.across)), 0);
});

test('links that go round in a circle or to nobody are named', () => {
  const link = (from: string, to: string) => ({ from, to, beside: false });
  assert.throws(() => rowsOf(['a', 'b'], [link('a', 'b'), link('b', 'a')]), /round in a circle/);
  assert.throws(() => rowsOf(['a'], [link('a', 'zoe')]), /zoe is not on record/);
});

test('a Chinese sign is as wide as two letters, so that names in a map keep clear of each other', () => {
  assert.ok(wideOf('北京市朝阳区', 15) >= 6 * 15);
  assert.ok(wideOf('Ada', 15) < 3 * 9);
});
