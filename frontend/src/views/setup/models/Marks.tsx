import type { Capability } from "@/api/contract";
import type { Standing } from "./ability";
import { standingOf } from "./ability";
import styles from "./Models.module.css";

const words: Record<Standing, string> = { tested: "Tested here", said: "Gateway says so", unknown: "Not known" };

function Mark({ standing }: { standing: Standing }) {
  return <i className={styles.mark} data-standing={standing} aria-hidden="true" />;
}

export function MarkKey() {
  return (
    <span className={styles.key}>
      {(Object.keys(words) as Standing[]).map((standing) => (
        <span key={standing}>
          <Mark standing={standing} />
          {words[standing]}
        </span>
      ))}
    </span>
  );
}

/** Yes or no, with a mark for who says so. */
export function Ability({ capability }: { capability: Capability }) {
  const standing = standingOf(capability);
  return (
    <span className={styles.ability}>
      <Mark standing={standing} />
      {capability.value === null ? <span className="visually-hidden">Not known</span> : capability.value ? "Yes" : "No"}
      {capability.value !== null && <span className="visually-hidden">, {words[standing].toLowerCase()}</span>}
    </span>
  );
}
