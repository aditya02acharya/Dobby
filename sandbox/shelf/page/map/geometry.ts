// Where things stand on a map. Streets are in metres from the middle of the district, regions in
// degrees; north is up in both.
export type Point = readonly [x: number, y: number];

export interface Region {
  id: string;
  name: string;
  /** Rings, each a list of points, in degrees. */
  shape: Point[][];
  /** Where its name stands, if not in the middle of its largest ring. */
  at?: Point;
}

export interface View {
  /** Pixels for one unit of the map. */
  size: number;
  to: (point: Point) => [number, number];
}

const PLACES_KEEP = 130; // pixels for the names of places at the edges
const MARK_KEEPS = 24; // pixels from the middle of a mark to the sides of the map
const CREDIT_KEEPS = 36; // the same to its top and its foot, where the credit stands

const bounds = (points: readonly Point[]) => {
  const [xs, ys] = [points.map(([x]) => x), points.map(([, y]) => y)];
  // Not Math.min(...): a border has more points than a function takes arguments.
  const least = (all: number[]) => all.reduce((a, b) => Math.min(a, b), Infinity);
  const most = (all: number[]) => all.reduce((a, b) => Math.max(a, b), -Infinity);
  return { left: least(xs), right: most(xs), low: least(ys), high: most(ys) };
};

const view = (
  centre: Point, size: number, width: number, height: number, narrower = 1,
): View => ({
  size,
  to: ([x, y]) => [
    width / 2 + (x - centre[0]) * narrower * size,
    height / 2 - (y - centre[1]) * size,
  ],
});

export function regionsView(regions: readonly Region[], width: number, height: number): View {
  const { left, right, low, high } = bounds(regions.flatMap(({ shape }) => shape.flat()));
  const middle: Point = [(left + right) / 2, (low + high) / 2];
  const narrower = Math.cos((middle[1] * Math.PI) / 180); // degrees of longitude, away from the equator
  const size = Math.min(width / ((right - left) * narrower), height / (high - low));
  return view(middle, size, width, height, narrower);
}

/**
 * Streets fill the room, as near as the places allow. They show nothing beyond the record, unless
 * a place would be cut off otherwise.
 * `half`: how far the record goes in each direction. `closer`: the point to look at from near.
 */
export function streetsView(
  half: number, places: readonly Point[], width: number, height: number, closer?: Point,
): View {
  const { left, right, low, high } = bounds(places);
  let size = Math.max(width, height) / (2 * half);
  let centre: Point = [0, 0];
  if (places.length) {
    const across = (width - PLACES_KEEP) / (right - left || 1);
    const up = (height - PLACES_KEEP) / (high - low || 1);
    const room = (side: number, keeps: number) => Math.max(side - 2 * keeps, side / 2);
    size = Math.min(
      Math.max(size, Math.min(across, up, width / 500)),
      room(width, MARK_KEEPS) / (right - left || 1), room(height, CREDIT_KEEPS) / (high - low || 1));
    centre = [(left + right) / 2, (low + high) / 2];
  }
  if (closer) [size, centre] = [size * 1.8, closer];
  const inside = (value: number, side: number, keeps: number, first: number, last: number) => {
    const most = Math.max(0, half - side / 2 / size);
    const within = Math.max(-most, Math.min(most, value));
    if (closer || !places.length) return within;
    const reach = (side / 2 - keeps) / size;
    return Math.max(last - reach, Math.min(first + reach, within));
  };
  const middle: Point = [
    inside(centre[0], width, MARK_KEEPS, left, right), inside(centre[1], height, CREDIT_KEEPS, low, high)];
  return view(middle, size, width, height);
}

export const outline = ({ to }: View, points: readonly Point[], closed = false): string =>
  `M${points.map((point) => to(point).map((each) => each.toFixed(1)).join(' ')).join('L')}` +
  (closed ? 'Z' : '');

/** The middle of the largest ring of a region. */
export function middleOf({ shape, at }: Region): Point {
  if (at) return at;
  let largest = { area: 0, x: 0, y: 0 };
  for (const ring of shape) {
    const now = { area: 0, x: 0, y: 0 };
    ring.forEach(([x, y], index) => {
      const [nextX, nextY] = ring[(index + 1) % ring.length] ?? [x, y];
      const part = x * nextY - nextX * y;
      now.area += part;
      now.x += (x + nextX) * part;
      now.y += (y + nextY) * part;
    });
    if (Math.abs(now.area) > Math.abs(largest.area)) largest = now;
  }
  return [largest.x / largest.area / 3, largest.y / largest.area / 3];
}

/** Moves marks apart that stand on nearly one spot, so that each can be read and pressed. */
export function apart(marks: readonly { at: [number, number]; radius: number }[]): void {
  for (let round = 0; round < 12; round += 1) {
    marks.forEach((one, index) => {
      for (const other of marks.slice(index + 1)) {
        const [dx, dy] = [other.at[0] - one.at[0], other.at[1] - one.at[1]];
        const between = Math.hypot(dx, dy);
        const missing = one.radius + other.radius - between;
        if (missing <= 0) continue;
        const [x, y] = between ? [dx / between, dy / between] : [1, 0];
        one.at = [one.at[0] - (x * missing) / 2, one.at[1] - (y * missing) / 2];
        other.at = [other.at[0] + (x * missing) / 2, other.at[1] + (y * missing) / 2];
      }
    });
  }
}
