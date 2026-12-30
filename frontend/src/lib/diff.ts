// How two texts differ, by words. For texts that only the browser has side by side, such as two
// versions of a letter; versions of a deliverable are compared by the server.

export interface Stretch {
  before: string;
  after: string;
  changed: boolean;
}

/** Above this many comparisons the texts are treated as different altogether. */
const MOST_WORK = 4_000_000;

/** An address, a date with dashes, a number with commas or an amount stays one word, so that it is replaced as a whole. */
const WORDS = /\s+|[\p{L}\p{N}\p{Sc}](?:[^\s“”"()<>]*[\p{L}\p{N}%])?|./gsu;

const words = (text: string) => text.match(WORDS) ?? [];
const lines = (text: string) => text.match(/[^\n]*\n|[^\n]+/g) ?? [];

/** The two texts in order, as stretches that are the same and stretches that differ. */
export function compareTexts(before: string, after: string): Stretch[] {
  const byLine = compare(lines(before), lines(after));
  return joined(byLine.flatMap((stretch) => (stretch.changed ? compare(words(stretch.before), words(stretch.after)) : [stretch])));
}

/** The longest common subsequence, after setting aside what both share at each end. */
function compare(before: readonly string[], after: readonly string[]): Stretch[] {
  let start = 0;
  while (start < before.length && before[start] === after[start]) start += 1;
  let end = 0;
  while (end < Math.min(before.length, after.length) - start && before.at(-1 - end) === after.at(-1 - end)) end += 1;

  const old = before.slice(start, before.length - end);
  const now = after.slice(start, after.length - end);
  return merge([
    same(before.slice(0, start)),
    ...(old.length * now.length > MOST_WORK ? [differs(old, now)] : align(old, now)),
    same(end > 0 ? before.slice(-end) : []),
  ]);
}

const same = (parts: readonly string[]): Stretch => ({ before: parts.join(""), after: parts.join(""), changed: false });
const differs = (before: readonly string[], after: readonly string[]): Stretch => ({
  before: before.join(""),
  after: after.join(""),
  changed: true,
});

function align(old: readonly string[], now: readonly string[]): Stretch[] {
  const width = now.length + 1;
  // lengths[i * width + j]: how much is common to what follows position i of the old and j of the new
  const lengths = new Uint32Array((old.length + 1) * width);
  for (let i = old.length - 1; i >= 0; i -= 1) {
    for (let j = now.length - 1; j >= 0; j -= 1) {
      lengths[i * width + j] =
        old[i] === now[j]
          ? lengths[(i + 1) * width + j + 1]! + 1
          : Math.max(lengths[(i + 1) * width + j]!, lengths[i * width + j + 1]!);
    }
  }
  const stretches: Stretch[] = [];
  let [i, j] = [0, 0];
  while (i < old.length || j < now.length) {
    if (i < old.length && j < now.length && old[i] === now[j]) {
      stretches.push(same([old[i]!]));
      i += 1;
      j += 1;
    } else if (j === now.length || (i < old.length && lengths[(i + 1) * width + j]! >= lengths[i * width + j + 1]!)) {
      stretches.push(differs([old[i]!], []));
      i += 1;
    } else {
      stretches.push(differs([], [now[j]!]));
      j += 1;
    }
  }
  return stretches;
}

/** Joins neighbours, and takes a lone space or comma between two changes into them: people read phrases. */
function joined(stretches: readonly Stretch[]): Stretch[] {
  const merged = merge(stretches);
  return merge(
    merged.map((stretch, index) => {
      const between = merged[index - 1]?.changed === true && merged[index + 1]?.changed === true;
      const trivial = !stretch.before.includes("\n") && !/[\p{L}\p{N}]/u.test(stretch.before);
      return between && trivial ? differs([stretch.before], [stretch.after]) : stretch;
    }),
  );
}

function merge(stretches: readonly Stretch[]): Stretch[] {
  const merged: Stretch[] = [];
  for (const { before, after, changed } of stretches) {
    if (before === "" && after === "") continue;
    const last = merged.at(-1);
    if (last?.changed === changed) {
      last.before += before;
      last.after += after;
    } else {
      merged.push({ before, after, changed });
    }
  }
  return merged;
}
