import type { ReactNode } from "react";
import { createContext, use } from "react";
import styles from "./Manuscript.module.css";

/** How one place is drawn now. */
export interface SpotLook {
  /** The open question is about it, or somebody has just gone there. */
  lit?: boolean;
  /** An answer puts this in its place. "" when it goes. */
  becomes?: string | null;
  /** An answer puts this after it. */
  adds?: string;
  /** Somebody has decided so. Until then it is in pencil. */
  ink?: boolean;
  wrong?: boolean;
  note?: string;
  /** Under the note, what became of it. */
  became?: string;
  /** Whether a check found it, Dobby only points at it, or a person said it. */
  by?: "check" | "dobby" | "person";
}

const nothing: SpotLook = {};

/** What every marked place needs to know, by its key. */
export const Spots = createContext<ReadonlyMap<string, SpotLook>>(new Map());

/** Words that something is asked or said about. `spots` holds their keys, and `ends` those that end here. */
export function SpotWords({ spots, ends = "", children }: { spots: string; ends?: string; children?: ReactNode }) {
  const looks = use(Spots);
  const here = spots.split(" ").map((key) => looks.get(key) ?? nothing);
  const ending = ends.split(" ").map((key) => looks.get(key) ?? nothing);
  const goes = here.some(({ becomes }) => typeof becomes === "string");
  return (
    <span className={styles.spot} data-spot={spots} data-lit={here.some(({ lit }) => lit) || undefined} data-wrong={here.some(({ wrong }) => wrong) || undefined}>
      {goes ? <del>{children}</del> : children}
      {ending.map((look, index) => (
        // oxlint-disable-next-line react/no-array-index-key -- a place is only its turn here
        <Becomes key={index} look={look} />
      ))}
    </span>
  );
}

/** What an answer would write there, in pencil, or what was decided, in ink. */
export function Becomes({ look: { becomes, adds, ink } }: { look: SpotLook }) {
  const words = [becomes, adds].filter(Boolean).join(" ");
  if (!words) return null;
  return (
    <>
      {" "}
      <ins className={styles.draft} data-ink={ink || undefined}>
        {words}
      </ins>
    </>
  );
}

/** What has to be said of the places in the block above. `places` are those that had no words of their own to mark. */
export function SpotNotes({ spots, places }: { spots: string; places?: string }) {
  const looks = use(Spots);
  const said = new Set<string>();
  return (
    <>
      {places && <span data-spot={places} />}
      {spots.split(" ").map((key) => {
        const look = looks.get(key) ?? nothing;
        if (!look.note || said.has(look.note)) return null;
        said.add(look.note);
        return <Note key={key} look={look} />;
      })}
    </>
  );
}

/** It is about the work and not in it: Dobby's own is in pencil, what a person said in ink, and what a check found is black. */
export function Note({ look: { note, became, by } }: { look: SpotLook }) {
  return (
    <p className={styles.note} data-by={by} dir="auto">
      {note}
      {became && <span>{became}</span>}
    </p>
  );
}
