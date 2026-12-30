import { Link } from "@tanstack/react-router";
import { useMemo, useState } from "react";
import type { Claim } from "@/api/contract";
import { useDeliverableContent } from "@/api/deliverables";
import { Button, TextButton } from "@/components/Button";
import { Loaded } from "@/components/Loaded";
import { Manuscript } from "@/components/Manuscript";
import { Popover } from "@/components/Popover";
import { Sheet } from "@/components/Sheet";
import { Stamp } from "@/components/Stamp";
import { claimsOf } from "@/lib/clauses";
import { copyText } from "@/lib/clipboard";
import { speaks } from "@/lib/speaks";
import { useIsPhone } from "@/lib/useMediaQuery";
import { Instruct } from "../brief/Instruct";
import { GapList } from "../GapList";
import { DeleteJob } from "../limits/DeleteJob";
import { Verbs } from "../limits/Verbs";
import { useProof } from "../proof";
import { Speaking, spokenCount, spokenOf } from "../why/Speaking";
import { Answer, chosenIn } from "../why/Why";
import { withSources } from "./copy";
import styles from "./DirectAnswer.module.css";

/** An answer of more characters than this is read as text, and not at a glance. */
const LONG = 260;

/** A small question gets a small answer: one slip of white, why it is so, and a way to go on. */
export function DirectAnswer({ asked }: { asked: number }) {
  const { job, search, go, open, mayAct } = useProof();
  const isPhone = useIsPhone();
  const answer = job.deliverables.find((each) => each.current_version > 0)!;
  const content = useDeliverableContent(job.id, answer.id, answer.current_version);
  const claims = useMemo(() => claimsOf(answer, content.data, job.claims), [answer, content.data, job.claims]);
  // The answer is short, so what it rests on stands beside it from the start.
  const first = claims[0];
  const chosen = chosenIn(job, search) ?? (first && { ref: `c${first.number}`, title: first.text, claim: first });
  const current = chosen?.claim;
  const spoken = { ...spokenOf(job, claims.filter((claim) => claim !== current)), spelled: true };
  const { outcome } = job;
  return (
    <div className={styles.answer}>
      <h1 className="ink">{job.request}</h1>
      <div className={styles.slip}>
        <Loaded query={content} reading="Reading the answer">
          {({ text, marks }) => (
            <Sheet className={styles.paper} data-long={(text ?? "").length > LONG || undefined}>
              <Manuscript text={text ?? ""} marks={marks} claims={claims} currentClaim={current?.number ?? null} onClaim={(claim) => go({ claim })} says={speaks} />
            </Sheet>
          )}
        </Loaded>
      </div>
      {chosen && (
        <div className={styles.why}>
          <h2>Why</h2>
          <Answer key={chosen.ref} chosen={chosen} />
          {spokenCount(spoken) > 0 && <Speaking {...spoken} />}
        </div>
      )}
      <div className={styles.after}>
        {job.status !== "complete" && (
          <p>
            <Stamp job={job} />
          </p>
        )}
        {outcome && outcome.gaps.length > 0 && <GapList gaps={outcome.gaps} />}
        {outcome?.disclosures.map((each) => (
          <p key={each} className="quiet small">
            {each}
          </p>
        ))}
        <div className={styles.acts}>
          {content.data && <Copy text={content.data.text ?? ""} claims={claims} />}
          <Verbs />
        </div>
        {mayAct && isPhone && <Button onClick={() => open("instruct")}>Go on with this job</Button>}
        {mayAct && <Instruct asked={asked} />}
        <Popover trigger={<TextButton className="small">More</TextButton>} title="This answer">
          <div className={styles.more}>
            <Link to="/jobs/$id/replay" params={{ id: job.id }}>
              How it went
            </Link>
            {mayAct && (
              <Link to="/new" search={{ from: job.id }}>
                Start another like it
              </Link>
            )}
            {mayAct && <DeleteJob />}
          </div>
        </Popover>
      </div>
    </div>
  );
}

function Copy({ text, claims }: { text: string; claims: readonly Claim[] }) {
  const { job } = useProof();
  const [state, setState] = useState<"ready" | "copied" | "refused">("ready");
  const copy = async () => setState((await copyText(withSources(text, claims, job.sources))) ? "copied" : "refused");
  return (
    <>
      <Button onClick={() => void copy()}>{state === "copied" ? "Copied" : claims.length > 0 ? "Copy with its source" : "Copy"}</Button>
      {state === "refused" && <p role="alert">Your browser did not allow copying. Select the words instead.</p>}
    </>
  );
}
