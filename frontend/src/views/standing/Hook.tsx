import { Copyable } from "@/components/Copyable";
import styles from "./WorkSheet.module.css";

/** The address another program calls to start the work, and a line that tries it. */
export function Hook({ path }: { path: string }) {
  const address = new URL(path, location.origin).href;
  return (
    <div className={styles.hook}>
      <Copyable label="Address to call" text={address} />
      <Copyable label="To try it from a terminal" text={curlFor(address)} />
      <p className="quiet small">
        Whoever has this address can start this work, so keep it like a password. It takes up to 256 kB of JSON. If the program
        sends a delivery id, the same delivery starts the work only once.
      </p>
    </div>
  );
}

export function curlFor(address: string): string {
  return [`curl -X POST '${address}'`, "-H 'Content-Type: application/json'", `-d '{"text": "A first try"}'`].join(" \\\n  ");
}
