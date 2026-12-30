import type { ReactNode } from "react";
import { useSession } from "@/api/session";
import styles from "./Setup.module.css";

/** Everyone may read the setup. The server lets only an owner change it, so nobody else is offered to. */
export function useIsOwner(): boolean {
  const person = useSession().data?.person;
  return person?.role === "owner";
}

/** Switches off every control inside for people who may not use them, and says why once. */
export function OwnersOnly({ children }: { children: ReactNode }) {
  const owner = useIsOwner();
  return (
    <fieldset className={styles.owners} disabled={!owner}>
      {!owner && <p className={`quiet ${styles.note}`}>You can read this. Only an owner can change it.</p>}
      {children}
    </fieldset>
  );
}
