import type { CommandCreate, LimitsInput, LockedPassage } from "@/api/contract";
import { useGateways, useModels, useSettings } from "@/api/setup";
import { Tick } from "@/components/Field";
import { DeadlineBlank, MoneyBlank, WorkingTimeBlank } from "@/components/LimitsSentence";
import { ModelPicker } from "@/components/ModelPicker";
import { count } from "@/lib/time";
import { useNow } from "@/lib/useNow";
import { useProof } from "../proof";
import styles from "./Rounds.module.css";

/** What a new round may have of its own. Whatever is missing stays as it is. */
export interface RoundTerms {
  limits: LimitsInput;
  model: string | null;
  reviewModel: string | null;
  /** The cited sources are opened again before anything else. */
  afresh: boolean;
}

export const AS_BEFORE: RoundTerms = { limits: {}, model: null, reviewModel: null, afresh: false };

/** The terms as the server takes them, without those that were left alone. */
export const termsOf = ({ limits, model, reviewModel }: RoundTerms): Pick<CommandCreate, "limits" | "model" | "review_model"> => ({
  ...(Object.keys(limits).length > 0 && { limits }),
  ...(model && { model }),
  ...(reviewModel && { review_model: reviewModel }),
});

export const AFRESH = "Open the cited sources again first.";
/** Days. Pages change, and what is younger than this is what the last round read. */
const OLD = 30;

/** "Up to $5.00 and 2 hours for this round, when it is ready, with Heron large, judged by Quarry 2." */
export function Terms({ terms, onChange }: { terms: RoundTerms; onChange: (terms: RoundTerms) => void }) {
  const { job } = useProof();
  const settings = useSettings().data;
  const models = useModels().data;
  const gateways = useGateways().data;
  const now = useNow();
  if (!settings || !models || !gateways) return null;
  const { limits } = terms;
  const setLimit = <K extends keyof LimitsInput>(field: K, value: LimitsInput[K]) => {
    const { [field]: _, ...rest } = limits;
    onChange({ ...terms, limits: value === job.limits[field] ? rest : { ...rest, [field]: value } });
  };
  const { deadline_at: past } = job.limits;
  const offered = { models, gateways, organisation: settings.organisation, limits: job.limits };
  return (
    <div className={styles.terms}>
      <p>
        Up to{" "}
        <MoneyBlank
          value={limits.budget_usd ?? job.limits.budget_usd}
          set={limits.budget_usd !== undefined}
          ceiling={settings.organisation.max_job_usd}
          onChange={(amount) => setLimit("budget_usd", amount)}
        />{" "}
        and{" "}
        <WorkingTimeBlank
          value={limits.working_minutes === undefined ? job.limits.working_minutes : limits.working_minutes}
          fallback={job.limits.working_minutes}
          set={limits.working_minutes !== undefined}
          onChange={(minutes) => setLimit("working_minutes", minutes)}
        />{" "}
        for this round, finishing{" "}
        <DeadlineBlank value={limits.deadline_at === undefined ? stillAhead(past, now) : limits.deadline_at} set={limits.deadline_at !== undefined} onChange={(moment) => setLimit("deadline_at", moment)} />.{" "}
        <ModelPicker {...offered} label="Model that does the work" value={terms.model} usual={job.model} onChange={(model) => onChange({ ...terms, model })} /> does the work,{" "}
        <ModelPicker {...offered} label="Model that checks it" value={terms.reviewModel} usual={job.review_model || job.model} onChange={(reviewModel) => onChange({ ...terms, reviewModel })} /> checks it.
      </p>
      <Afresh terms={terms} onChange={onChange} />
    </div>
  );
}

const stillAhead = (deadline: string | null, now: number): string | null => (deadline !== null && Date.parse(deadline) > now ? deadline : null);

function Afresh({ terms, onChange }: { terms: RoundTerms; onChange: (terms: RoundTerms) => void }) {
  const { job } = useProof();
  const now = useNow();
  const cited = new Set(job.claims.flatMap((claim) => claim.evidence).map((passage) => passage.source_id));
  const read = job.sources.filter((source) => source.kind === "web" && cited.has(source.id)).map((source) => Date.parse(source.retrieved_at));
  const days = Math.floor((now - Math.min(...read)) / 86_400_000);
  if (read.length === 0 || days < OLD) return null;
  return (
    <Tick
      label={`Open the cited sources again first; the oldest was read ${count(days, "day")} ago`}
      checked={terms.afresh}
      onChange={(event) => onChange({ ...terms, afresh: event.target.checked })}
    />
  );
}

export interface FixedWordsProps {
  passages: readonly LockedPassage[];
  released: readonly string[];
  onChange: (released: string[]) => void;
}

/** An instruction about words that a person fixed can do nothing until they let go of them. */
export function FixedWords({ passages, released, onChange }: FixedWordsProps) {
  return passages.map(({ id, text }) => (
    <div key={id} className={styles.fixed}>
      <p>
        You fixed these words: <q>{text.length > 90 ? `${text.slice(0, 88).trimEnd()}…` : text}</q>
      </p>
      <Tick
        label="Dobby may change them for this"
        checked={released.includes(id)}
        onChange={(event) => onChange(event.target.checked ? [...released, id] : released.filter((each) => each !== id))}
      />
    </div>
  ));
}
