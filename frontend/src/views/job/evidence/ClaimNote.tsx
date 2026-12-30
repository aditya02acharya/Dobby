import { useSendCommand } from "@/api/commands";
import type { Claim } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { RegistrationMark } from "@/components/RegistrationMark";
import { claimStanding, claimWords, passageStanding } from "@/lib/evidence";
import { count } from "@/lib/time";
import { list } from "@/lib/words";
import { ConflictTable } from "../brief/Conflicts";
import { askForProof, useProof } from "../proof";
import styles from "./Evidence.module.css";
import { PassageView } from "./PassageView";

export interface ClaimNoteProps {
  claim: Claim;
  current: boolean;
  /** Its words have scrolled away, so only its first line stays. */
  away?: boolean;
  /** Says what the claim is, where no sheet beside it shows its words. */
  spelled?: boolean;
  /** Before the title in a list: "Slide 2". */
  place?: string | undefined;
  /** False where there is no place to write an instruction. */
  changeable?: boolean;
  onSelect: () => void;
}

/** The evidence for one claim, in the margin: a line for each, and everything for the current one. */
export function ClaimNote({ claim, current, away = false, spelled = false, place, changeable = true, onSelect }: ClaimNoteProps) {
  const { job } = useProof();
  const title = titleOf(claim, (id) => job.sources.find((source) => source.id === id)?.title);
  const status = statusOf(claim);
  const own = claim.evidence.length === 0;
  const telling = claim.evidence.find((passage) => passageStanding(passage) === claimStanding(claim)) ?? claim.evidence[0];
  return (
    <>
      <h3 className={styles.head}>
        <button type="button" aria-expanded={current && !away} onClick={onSelect}>
          <span className={styles.number}>
            <span className="visually-hidden">Claim </span>
            {claim.number}
          </span>
          <span>
            <span className={styles.noteTitle}>{spelled ? claim.text : title}</span>
            {(!current || away) && (
              <span className={styles.status}>{(away ? ["Show it in the text"] : [place, spelled && title, status]).filter(Boolean).join(". ")}</span>
            )}
          </span>
          {telling && <RegistrationMark passage={telling} />}
          {own && claim.kind === "calculation" && <RegistrationMark calculation={calculationState(claim)} />}
        </button>
      </h3>
      {current && !away && (
        <div className={styles.body}>
          {own ? <Own claim={claim} /> : <Passages claim={claim} />}
          {claim.warnings.map((warning) => (
            <p key={warning}>{warning}</p>
          ))}
          <AlsoIn claim={claim} />
          <Disagreement claim={claim} />
          {changeable && <ClaimVerbs claim={claim} />}
        </div>
      )}
    </>
  );
}

function titleOf(claim: Claim, sourceTitle: (id: string) => string | undefined): string {
  if (claim.evidence.length === 0) {
    if (claim.kind !== "calculation") return claimWords(claim);
    return claim.inputs.length > 0 ? `Worked out from ${claim.inputs.join(" and ")}` : "Worked out";
  }
  const titles = new Set(claim.evidence.map((passage) => sourceTitle(passage.source_id) ?? "A source that is no longer here"));
  return titles.size === 1 ? [...titles][0]! : `${count(claim.evidence.length, "passage")} from ${count(titles.size, "source")}`;
}

/** The second line of a note. Without a passage the title has said it already, except for a calculation. */
function statusOf(claim: Claim): string {
  if (claim.evidence.length > 0) return claimWords(claim);
  if (claim.kind !== "calculation") return "";
  return { agrees: "The working adds up", differs: "The working does not add up", unchecked: "No working was recorded" }[calculationState(claim)];
}

/** Warnings on a calculation are about working that does not add up. */
const calculationState = (claim: Claim) => (claim.warnings.length > 0 ? "differs" : claim.working ? "agrees" : "unchecked");

function Passages({ claim }: { claim: Claim }) {
  const titled = claim.evidence.length > 1;
  return claim.evidence.map((passage) => <PassageView key={passage.id} passage={passage} titled={titled} />);
}

const ownWords: Record<Claim["kind"], string> = {
  finding: "It is stated as a fact, and nothing here shows it.",
  estimate: "Dobby’s own estimate. No source gives this figure.",
  interpretation: "No source says this. Dobby concluded it.",
  calculation: "",
  unknown: "Dobby found nothing that settles this.",
};

/** A conclusion or a calculation has no passage. It shows its working and what it rests on. */
function Own({ claim }: { claim: Claim }) {
  const { job, go } = useProof();
  const inputs = claim.inputs.flatMap((number) => job.claims.find((each) => each.number === number) ?? []);
  return (
    <>
      {claim.working && <p className={styles.working}>{claim.working}</p>}
      {/* What the warnings say of one that does not add up stands under this. */}
      {claim.kind === "calculation" && claim.warnings.length === 0 && <p className="quiet">{statusOf(claim)}.</p>}
      {claim.kind !== "calculation" && <p>{ownWords[claim.kind]}</p>}
      {inputs.length > 0 && (
        <ul className={styles.inputs}>
          {inputs.map((input) => (
            <li key={input.id}>
              <TextButton onClick={() => go({ claim: input.number, check: undefined })}>{`${input.number}. ${input.text}`}</TextButton>
              <span className="quiet">{claimWords(input)}</span>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}

/** A figure that stands in several files. When it changes, Dobby has to see to all of them. */
function AlsoIn({ claim }: { claim: Claim }) {
  const { job, search } = useProof();
  const files = job.facts.filter((fact) => fact.claim_id === claim.id).flatMap((fact) => fact.deliverable_ids);
  const titles = job.deliverables.filter((each) => files.includes(each.id) && each.id !== search.deliverable).map((each) => each.title);
  if (new Set(files).size < 2) return null;
  return <p>{`The same figure is used in ${list(titles)}.`}</p>;
}

function Disagreement({ claim }: { claim: Claim }) {
  const { job } = useProof();
  return job.conflicts
    .filter((conflict) => conflict.claim_ids.includes(claim.id))
    .map((conflict) => (
      <details key={conflict.id} className={styles.disagree} open={!conflict.resolved}>
        <summary>{conflict.resolved ? "Sources disagreed on this" : "Sources disagree on this"}</summary>
        <ConflictTable conflict={conflict} />
      </details>
    ));
}

/** The same as selecting the words, for someone who uses a keyboard. */
function ClaimVerbs({ claim }: { claim: Claim }) {
  const { job, search, ended, mayAct, instruct } = useProof();
  const ask = useSendCommand(job.id);
  if (!mayAct) return null;
  const deliverableId = search.deliverable ?? claim.deliverable_ids[0] ?? job.deliverables[0]?.id;
  return (
    <p className={styles.verbs}>
      <TextButton onClick={() => instruct({ passage: claim.text, ...(deliverableId && { deliverableId }) })}>Change this</TextButton>
      <TextButton disabled={ask.isPending} onClick={() => ask.mutate(askForProof(claim.text, deliverableId, ended))}>
        Ask for proof
      </TextButton>
    </p>
  );
}
