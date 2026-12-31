import type { Claim } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { useProof } from "../proof";
import { Few } from "./Few";
import styles from "./Grounds.module.css";
import type { Grounds as Standing } from "./standsOn";
import { nothing } from "./targets";

const MOST = 5;

/** What a statement falls with. Each opens as what is selected, which is how one goes deeper. */
export function Grounds({ grounds: { statements, guesses } }: { grounds: Standing }) {
  const { job, go } = useProof();
  const sourceOf = ({ evidence }: Claim) => job.sources.find((each) => each.id === evidence[0]?.source_id)?.title;
  return (
    <section className={styles.grounds}>
      <h4>{statements.length + guesses.length === 1 ? "It could fall with this" : "It could fall with any of these"}</h4>
      <ul>
        <Few of={statements} most={MOST}>
          {({ claim, trouble }) => (
            <li key={claim.id}>
              <TextButton dir="auto" onClick={() => go({ ...nothing, claim: claim.number })}>
                {claim.text}
              </TextButton>
              <span className={trouble ? undefined : "quiet"} dir="auto">
                {trouble || sourceOf(claim) || claim.working || "Dobby concluded this."}
              </span>
            </li>
          )}
        </Few>
        <Few of={guesses} most={MOST}>
          {({ ref, text, question_id: asked }) => (
            <li key={ref} data-guess>
              <TextButton dir="auto" onClick={() => go({ ...nothing, why: ref })}>
                {text}
              </TextButton>
              <span dir="auto">{["Dobby assumed this.", job.questions.find(({ id }) => id === asked)?.text].filter(Boolean).join(" ")}</span>
            </li>
          )}
        </Few>
      </ul>
    </section>
  );
}
