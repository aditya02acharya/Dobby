// Where things stand that hang together: each below what it comes from, and close to it.
export interface Link {
  from: string;
  /** The second of two that something comes from together. */
  with?: string;
  to: string;
  beside: boolean;
}

export interface Spot {
  row: number;
  across: number;
}

/** The row and the place in it for each thing. A place is as wide as one thing, from nought on. */
export function rowsOf(things: readonly string[], links: readonly Link[]): Map<string, Spot> {
  for (const { from, with: second, to } of links) {
    for (const id of [from, second, to]) {
      if (id !== undefined && !things.includes(id)) throw new Error(`${id} is not on record`);
    }
  }
  const spots = new Map(things.map((id): [string, Spot] => [id, { row: 0, across: 0 }]));
  const at = (id: string): Spot => spots.get(id) as Spot;
  const down = links.filter(({ beside }) => !beside);
  putInRows(things, links, at);

  const rows: string[][] = [];
  for (const id of things) (rows[at(id).row] ??= []).push(id);
  for (const row of rows) row.forEach((id, index) => (at(id).across = index));
  const mean = (values: number[]) => values.reduce((a, b) => a + b, 0) / values.length;

  // Each moves towards what it hangs on, and neighbours push each other away, until it settles.
  for (let round = 0; round < 60; round += 1) {
    for (const row of rows) {
      for (const id of row) {
        const pulls = down.flatMap(({ from, to }) =>
          from === id ? [at(to).across] : to === id ? [at(from).across] : []);
        if (pulls.length) at(id).across = (at(id).across + mean(pulls)) / 2;
      }
      eachPair(row, at, (left, right, missing) => {
        right.across += missing / 2;
        left.across -= missing / 2;
      });
      eachPair(row, at, (_, right, missing) => (right.across += missing));
    }
  }
  // Then those that only hang on something above stand right under it.
  rows.forEach((row, index) => {
    if (!index || links.some(({ beside, from }) => beside && row.includes(from))) return;
    const under = new Map(row.map((id) => {
      const above = down.filter(({ to }) => to === id)
        .map(({ from, with: second = from }) => (at(from).across + at(second).across) / 2);
      return [id, above.length ? mean(above) : at(id).across];
    }));
    row.sort((a, b) => (under.get(a) ?? 0) - (under.get(b) ?? 0));
    for (const id of row) at(id).across = under.get(id) ?? 0;
    eachPair(row, at, (_, right, missing) => (right.across += missing));
  });
  const first = Math.min(...[...spots.values()].map(({ across }) => across));
  for (const spot of spots.values()) spot.across -= first;
  return spots;
}

function putInRows(
  things: readonly string[], links: readonly Link[], at: (id: string) => Spot,
): void {
  let moved = true;
  for (let round = 0; moved; round += 1) {
    if (round > things.length * 2) throw new Error('the links go round in a circle');
    moved = false;
    const lower = (id: string, row: number) => {
      if (at(id).row >= row) return;
      at(id).row = row;
      moved = true;
    };
    for (const { from, with: second, to, beside } of links) {
      if (beside) {
        lower(from, at(to).row);
        lower(to, at(from).row);
      } else {
        lower(to, at(from).row + 1);
        if (second !== undefined) lower(to, at(second).row + 1);
      }
    }
  }
}

function eachPair(
  row: string[], at: (id: string) => Spot, push: (left: Spot, right: Spot, missing: number) => void,
): void {
  row.slice(1).forEach((id, index) => {
    const [left, right] = [at(row[index] as string), at(id)];
    const missing = left.across + 1 - right.across;
    if (missing > 0) push(left, right, missing);
  });
}
