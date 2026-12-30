// The fixtures tell one story that happens on the morning of Wednesday 30 December 2026. The
// server moves every time in it so that "now" is when it is read, unless a test fixes the clock.

export const STORY_NOW = "2026-12-30T10:40:00Z";

/** `at("10:21")` is today, `at("2026-12-29 16:12")` any other day. */
export function at(moment: string): string {
  const [date, time] = moment.includes(" ") ? (moment.split(" ") as [string, string]) : ["2026-12-30", moment];
  return `${date}T${time.length === 5 ? `${time}:00` : time}Z`;
}

const ISO = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$/;

/** Moves every moment in an answer by the same number of milliseconds. */
export function moved<T>(value: T, by: number): T {
  if (by === 0) return value;
  if (typeof value === "string") return (ISO.test(value) ? new Date(Date.parse(value) + by).toISOString() : value) as T;
  if (Array.isArray(value)) return value.map((each) => moved(each as unknown, by)) as T;
  if (typeof value === "object" && value !== null) {
    return Object.fromEntries(Object.entries(value).map(([key, each]) => [key, moved(each as unknown, by)])) as T;
  }
  return value;
}
