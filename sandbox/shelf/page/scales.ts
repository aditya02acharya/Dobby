export type Range = readonly [low: number, high: number];

/** From a value to a place in the drawing. */
export const scale = ([low, high]: Range, start: number, end: number) => (value: number): number =>
  start + ((value - low) / (high - low)) * (end - start);

/** Round values between two others, about as many as asked for. */
export function ticks([low, high]: Range, about = 5): number[] {
  const raw = (high - low) / about;
  if (!(raw > 0) || !Number.isFinite(raw)) return [];
  const ten = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 2.5, 5].find((each) => each * ten >= raw) ?? 10) * ten;
  const found: number[] = [];
  for (let at = Math.ceil(low / step - 1e-9); at * step <= high + step * 1e-6; at += 1) {
    found.push(Number((at * step).toFixed(10)));
  }
  return found;
}
