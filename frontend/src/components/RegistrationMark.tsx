import type { Evidence } from "@/api/contract";
import styles from "./RegistrationMark.module.css";

type Registration = Pick<Evidence, "located" | "support">;

const OUT_OF_REGISTER = new Set<Evidence["support"]>(["partial", "overstated", "insufficient", "contradicted"]);

/**
 * Two questions about a passage. The circle: is it in the source? The cross: does it support the
 * claim? Only a centred cross in a whole circle is proof. `calculation` draws a square instead.
 *
 * Print `passageWords(evidence)` beside it. The mark is hidden from screen readers.
 */
export function RegistrationMark(props: { passage: Registration } | { calculation: "agrees" | "differs" | "unchecked" }) {
  const cross = "passage" in props ? crossOf(props.passage) : crossOfCalculation(props.calculation);
  return (
    <svg className={styles.mark} viewBox="0 0 22 22" aria-hidden="true">
      {"passage" in props ? <Circle located={props.passage.located} /> : <path d="M5.5 5.5h11v11h-11z" />}
      {cross === "centred" && <path d="M11 1v20M1 11h20" />}
      {cross === "open" && <path className={styles.open} d="M11 1v20M1 11h20" />}
      {cross === "off" && <path d="M14.5 1v20M1 7.5h20" />}
    </svg>
  );
}

function Circle({ located }: { located: Evidence["located"] }) {
  if (located === "not_found") return null;
  return <circle className={located === "near" ? styles.near : undefined} cx="11" cy="11" r="5.5" />;
}

type Cross = "centred" | "off" | "open";

function crossOf({ support }: Registration): Cross {
  if (support === "supported") return "centred";
  return OUT_OF_REGISTER.has(support) ? "off" : "open";
}

function crossOfCalculation(result: "agrees" | "differs" | "unchecked"): Cross {
  return ({ agrees: "centred", differs: "off", unchecked: "open" } as const)[result];
}
