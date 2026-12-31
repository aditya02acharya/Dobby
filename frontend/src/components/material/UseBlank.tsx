import { useState } from "react";
import type { MaterialUse, UseOrigin } from "@/api/contract";
import { BlankButton } from "@/components/BlankButton";
import { TextButton } from "@/components/Button";
import { Tick } from "@/components/Field";
import { Popover } from "@/components/Popover";
import type { Handed } from "@/lib/uses";
import { effectWords, usesFor } from "@/lib/uses";
import { materialWords } from "@/lib/words";
import styles from "./Material.module.css";

export interface UseBlankProps {
  /** "B, Board deck.pptx" */
  name: string;
  handed: Handed;
  use: MaterialUse;
  origin: UseOrigin;
  /** How many of its kind arrived together with it, itself included. */
  together?: number;
  onChoose: (use: MaterialUse, forAll: boolean) => void;
}

const isGuess = (origin: UseOrigin) => origin === "guessed" || origin === "inferred";

/** What something is for, as a blank: blue when Dobby guessed it, ink once a person chose. */
export function UseBlank({ name, handed, use, origin, together = 1, onChoose }: UseBlankProps) {
  const [forAll, setForAll] = useState(false);
  const [more, setMore] = useState(false);
  const { suits, others } = usesFor(handed);
  // Rules bind only once a person says so. Until then the file is there for its facts.
  const mayBind = use === "follow" && origin !== "chosen";
  const now = mayBind ? "May hold rules to follow" : materialWords[use];
  // What it is used for now is always among them, also where it is an unusual choice.
  const shown = more ? [...suits, ...others] : suits.includes(use) ? suits : [...suits, use];
  return (
    <Popover
      title={`What is ${name} for?`}
      hideTitle
      align="end"
      onOpenChange={(open) => !open && setMore(false)}
      trigger={
        <BlankButton set={origin === "chosen"} guessed={isGuess(origin)} aria-label={`${name}: ${now}${isGuess(origin) ? ", guessed by Dobby" : ""}`}>
          {now}
        </BlankButton>
      }
    >
      {(close) => (
        <>
          <ul className={styles.uses}>
            {shown.map((each) => (
              <li key={each}>
                <button
                  type="button"
                  aria-pressed={each === (mayBind ? "facts" : use)}
                  onClick={() => {
                    onChoose(each, together > 1 && forAll);
                    close();
                  }}
                >
                  <strong>{materialWords[each]}</strong>
                  <span>{effectWords[each]}</span>
                </button>
              </li>
            ))}
          </ul>
          {!more && others.some((each) => each !== use) && <TextButton onClick={() => setMore(true)}>Something else</TextButton>}
          {together > 1 && <Tick label={`For all ${together} like this that came together`} checked={forAll} onChange={(event) => setForAll(event.target.checked)} />}
        </>
      )}
    </Popover>
  );
}
