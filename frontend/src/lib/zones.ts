// Clock times in other places than the reader's. The browser knows every time zone, but only gives
// away one moment at a time, so a wall clock is turned into a moment by asking what it would show.

/** What a clock on the wall shows. `month` counts from 1. */
export interface Wall {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
}

const formats = new Map<string, Intl.DateTimeFormat>();

function formatFor(zone: string): Intl.DateTimeFormat {
  let format = formats.get(zone);
  if (!format) {
    format = new Intl.DateTimeFormat("en-GB", {
      timeZone: zone,
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
    });
    formats.set(zone, format);
  }
  return format;
}

export function localZone(): string {
  return new Intl.DateTimeFormat().resolvedOptions().timeZone;
}

export function isZone(zone: string): boolean {
  try {
    formatFor(zone);
    return true;
  } catch {
    return false;
  }
}

/** Every zone the browser knows, with the ones in use here first. */
export function zones(first: readonly string[]): string[] {
  return [...new Set([...first, "UTC", ...Intl.supportedValuesOf("timeZone")])];
}

/** "Europe/London" is read as "London". */
export function zoneWords(zone: string): string {
  return zone === "UTC" ? "UTC" : (zone.split("/").at(-1) ?? zone).replaceAll("_", " ");
}

export function wallAt(moment: number, zone: string): Wall {
  const parts = Object.fromEntries(formatFor(zone).formatToParts(moment).map(({ type, value }) => [type, Number(value)]));
  return { year: parts["year"]!, month: parts["month"]!, day: parts["day"]!, hour: parts["hour"]!, minute: parts["minute"]! };
}

/** The wall read as if it were in UTC, for comparing walls and for counting between them. */
export function wallNumber(wall: Wall): number {
  return Date.UTC(wall.year, wall.month - 1, wall.day, wall.hour, wall.minute);
}

/**
 * The moments at which a clock in `zone` shows this. Usually one. None when the clocks go forward
 * over it, and two, earliest first, when they go back over it.
 */
export function momentsOf(wall: Wall, zone: string): number[] {
  const wanted = wallNumber(wall);
  const day = 86_400_000;
  // The offsets on either side of any change that is near
  const offsets = new Set([wanted - day, wanted + day].map((near) => wallNumber(wallAt(near, zone)) - near));
  return [...offsets]
    .map((offset) => wanted - offset)
    .filter((moment) => wallNumber(wallAt(moment, zone)) === wanted)
    .toSorted((a, b) => a - b);
}

/** The first moment after a gap that swallowed this wall time. */
export function afterGap(wall: Wall, zone: string): number {
  const wanted = wallNumber(wall);
  const minute = 60_000;
  const offset = wallNumber(wallAt(wanted - 86_400_000, zone)) - (wanted - 86_400_000);
  // With the old offset the clock would show `wanted`, so the change lies at or before this.
  let moment = wanted - offset;
  while (wallNumber(wallAt(moment - minute, zone)) >= wanted) moment -= minute;
  return moment;
}
