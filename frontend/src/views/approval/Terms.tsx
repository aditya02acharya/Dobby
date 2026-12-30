import type { ReactNode } from "react";
import { useState } from "react";
import type { Action } from "@/api/contract";
import { Address } from "@/components/Address";
import { TextButton } from "@/components/Button";
import { future } from "@/lib/time";
import styles from "./Approval.module.css";
import type { Content } from "./content";
import type { Effect } from "./effect";
import { readRemarks } from "./effect";

export interface TermsProps {
  action: Action;
  content: Content;
  effect: Effect;
  open: boolean;
  now: number;
}

/** What a person agrees to and the content does not say: whether it goes outside, on what terms, and until when. */
export function Terms({ action, content, effect, open, now }: TermsProps) {
  return (
    <dl className={styles.facts}>
      <Fact name="To">
        <Destination action={action} />
      </Fact>
      {action.terms && <Fact name="Terms">{action.terms}</Fact>}
      <Fact name="Undo">{action.reversible ? "It can be undone afterwards" : `Not possible once ${effect.done}`}</Fact>
      {content.afterwards && (
        <Fact name="Afterwards">
          <Address>{content.afterwards.replace("Afterwards Dobby", "Dobby")}</Address>
        </Fact>
      )}
      {open && action.expires_at && (
        <Fact name="Decide by">
          {capital(future(action.expires_at, now))}. After that Dobby has to ask again
        </Fact>
      )}
    </dl>
  );
}

function capital(words: string): string {
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{children}</dd>
    </div>
  );
}

const SHOWN = 4;

/** Where it goes, whether that is outside, and anything about the address that is easy to miss. */
export function Destination({ action, brief = false }: { action: Action; brief?: boolean }) {
  const [all, setAll] = useState(false);
  const { outside, warnings } = readRemarks(action.destination_note);
  const isWeb = action.destination.includes("://");
  const places = isWeb ? [action.destination] : action.destination.split(", ");
  const shown = all ? places : places.slice(0, brief ? 1 : SHOWN);
  return (
    <>
      <ul className={styles.places}>
        {shown.map((place) => (
          <li key={place}>
            <Place address={place} />
          </li>
        ))}
      </ul>
      {places.length > shown.length && (
        <TextButton onClick={() => setAll(true)}>{brief ? `and ${places.length - 1} more` : `Show all ${places.length}`}</TextButton>
      )}
      {outside && <p className={styles.outside}>{outside}</p>}
      {warnings.map((warning) => (
        <p key={warning} className={styles.warning}>
          <strong>Look twice.</strong> {warning}.
        </p>
      ))}
    </>
  );
}

/** The host is what decides where something goes, so it is printed stronger than the rest. */
function Place({ address }: { address: string }) {
  const [, before = "", host = address, after = ""] = /^([a-z]+:\/\/|[^@]*@)([^/]+)(.*)$/i.exec(address) ?? [];
  return (
    <>
      {before}
      <strong>
        <Address>{host}</Address>
      </strong>
      <Address>{after}</Address>
    </>
  );
}
