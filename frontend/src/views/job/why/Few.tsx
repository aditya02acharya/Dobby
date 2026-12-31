import type { ReactNode } from "react";

/** The first of a list, and the others one press away. One more is shown rather than "1 more". */
export function Few<T>({ of, most, children }: { of: readonly T[]; most: number; children: (each: T) => ReactNode }) {
  const shown = of.length <= most + 1 ? of : of.slice(0, most);
  const others = of.slice(shown.length);
  return (
    <>
      {shown.map(children)}
      {others.length > 0 && (
        <li>
          <details>
            <summary>{`${others.length} more`}</summary>
            <ul>{others.map(children)}</ul>
          </details>
        </li>
      )}
    </>
  );
}
