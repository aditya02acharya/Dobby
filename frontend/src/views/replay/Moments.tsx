import { useEffect, useRef } from "react";
import { clock } from "@/lib/time";
import type { Moment } from "./story";

export interface MomentsProps {
  moments: readonly Moment[];
  current: number;
  onGo: (index: number) => void;
}

/** Everything that happened, in order. Choosing one goes there. */
export function Moments({ moments, current, onGo }: MomentsProps) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    list.current?.children[current]?.scrollIntoView({ block: "nearest" });
  }, [current]);
  return (
    <ol ref={list}>
      {moments.map((moment, index) => (
        <li key={moment.seq}>
          <button type="button" aria-current={index === current ? "step" : undefined} data-later={index > current || undefined} onClick={() => onGo(index)}>
            <time dateTime={moment.at}>{clock(moment.at)}</time>
            <span data-person={moment.by !== null || undefined} data-failed={moment.failed || undefined}>{moment.title}</span>
          </button>
        </li>
      ))}
    </ol>
  );
}
