/** A memory holds until the end of its last day, where the person is. */
export function endOfDay(date: string): string | null {
  return date === "" ? null : new Date(`${date}T23:59:59`).toISOString();
}

/** The same day as a date field writes it. */
export function lastDay(moment: string | null): string {
  if (moment === null) return "";
  const at = new Date(moment);
  return [at.getFullYear(), at.getMonth() + 1, at.getDate()].map((part) => String(part).padStart(2, "0")).join("-");
}
