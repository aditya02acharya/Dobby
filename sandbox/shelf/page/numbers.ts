/** The language that the page names, or English when it names none that exists. */
export function pageLanguage(): string {
  try {
    return Intl.getCanonicalLocales(document.documentElement.lang.replace('_', '-'))[0] ?? 'en';
  } catch {
    return 'en';
  }
}

/** A figure as people write it in the language of the page, with a real minus. */
export function number(
  value: unknown,
  places = 0,
  language: string = pageLanguage(),
): string {
  if (typeof value !== 'number') return String(value ?? '');
  return value
    .toLocaleString(language, {
      minimumFractionDigits: places,
      maximumFractionDigits: places,
      signDisplay: 'negative', // so that nothing is ever "-0"
    })
    .replace('-', '−');
}

export const clamp = (value: number, low: number, high: number): number =>
  Math.max(low, Math.min(high, value));

/** The nearest value that a field with this step can have. Its steps begin at its lowest value. */
export const stepped = (value: number, step: number, low = 0): number =>
  Number((low + Math.round((value - low) / step) * step).toPrecision(14)); // 0.3, not 0.30000000000000004

/** The highest value that a step leads to. */
export const lastStep = (low: number, high: number, step: number): number =>
  low + Math.floor((high - low) / step + 1e-6) * step; // 0.8 / 0.1 is a little less than 8

/** How many places it takes to write each of these values as it is, and not rounded. */
export const placesOf = (values: readonly number[]): number =>
  Math.max(0, ...values.map((value) => String(Number(value.toFixed(6))).split('.')[1]?.length ?? 0));

/** How many places a value needs so that something of it is left on an axis this long. */
export const placesFor = (range: number): number => clamp(1 - Math.floor(Math.log10(range)), 0, 6);
