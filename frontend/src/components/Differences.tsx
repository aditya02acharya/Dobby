import type { Stretch } from "@/lib/diff";

/** Words that were removed and added, told apart by the strike and the underline and named for screen readers. */
export function Differences({ stretches }: { stretches: readonly Stretch[] }) {
  return stretches.map((stretch, index) => (
    // oxlint-disable-next-line react/no-array-index-key -- a stretch is only its place in the text
    <Difference key={index} {...stretch} />
  ));
}

export function Difference({ before, after, changed }: Stretch) {
  if (!changed) return after;
  return (
    <>
      {before && (
        <del>
          <span className="visually-hidden">Removed: </span>
          {before}
        </del>
      )}
      {before && after && !/\s$/.test(before) && " "}
      {after && (
        <ins>
          <span className="visually-hidden">Added: </span>
          {after}
        </ins>
      )}
    </>
  );
}
