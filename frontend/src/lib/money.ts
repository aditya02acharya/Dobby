// The API sends money as decimal strings in US dollars. Arithmetic on it belongs to the server;
// these functions only show it and read what a person types.

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

/** "5.8412" becomes "$5.84". An amount that would round to nothing says so instead of "$0.00". */
export function formatMoney(amount: string | number): string {
  const value = Number(amount);
  if (value > 0 && value < 0.005) return "under $0.01";
  return dollars.format(value);
}

/** Prices per million tokens can be very small, so they keep the digits they need. */
export function formatPrice(amount: string | number): string {
  const value = Number(amount);
  const digits = value !== 0 && value < 0.1 ? 4 : 2;
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: digits,
  }).format(value);
}

/** Reads "$12", "12.50" or "1,200" as a decimal string, or null when it is not an amount. */
export function readMoney(text: string): string | null {
  const plain = text.trim().replace(/^\$/, "").replaceAll(",", "").trim();
  return /^\d+(\.\d{1,6})?$/.test(plain) ? plain : null;
}

/** A part of a limit as a percentage from 0 to 100, for bars. */
export function percentOf(part: string | number, whole: string | number | null): number {
  const limit = Number(whole ?? 0);
  // A limit of nothing is full as soon as anything is spent.
  if (limit <= 0) return whole !== null && Number(part) > 0 ? 100 : 0;
  return Math.min(100, Math.max(0, (Number(part) / limit) * 100));
}
