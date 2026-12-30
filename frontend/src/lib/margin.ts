// Places notes in the margin beside the passages they belong to.

export interface MarginNote {
  id: string;
  /** Where its passage is, in pixels from the top of the margin. */
  anchor: number;
  height: number;
}

/**
 * Returns the top of each note. The current note sits level with its passage. Those above it are
 * pushed up and those below it down, so notes never overlap. Without a current note, the first
 * one leads. Notes are placed in the order given.
 */
export function placeNotes(notes: readonly MarginNote[], currentId: string | null, gap = 12): Map<string, number> {
  const tops = new Map<string, number>();
  if (notes.length === 0) return tops;
  const pivot = Math.max(0, notes.findIndex((note) => note.id === currentId));
  const above = notes.slice(0, pivot);
  const lead = notes[pivot]!;
  const roomNeeded = above.reduce((sum, note) => sum + note.height + gap, 0);
  const leadTop = Math.max(lead.anchor, roomNeeded);

  stack(above, 0, gap, tops);
  let ceiling = leadTop;
  for (const note of above.toReversed()) {
    ceiling = Math.min(tops.get(note.id)!, ceiling - gap - note.height);
    tops.set(note.id, ceiling);
  }
  tops.set(lead.id, leadTop);
  stack(notes.slice(pivot + 1), leadTop + lead.height + gap, gap, tops);
  return tops;
}

/** Puts each note level with its passage, or just under the note before it. */
function stack(notes: readonly MarginNote[], from: number, gap: number, tops: Map<string, number>): void {
  let floor = from;
  for (const note of notes) {
    const top = Math.max(note.anchor, floor);
    tops.set(note.id, top);
    floor = top + note.height + gap;
  }
}
