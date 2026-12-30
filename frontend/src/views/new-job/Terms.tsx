import type { Gateway, LimitsInput, ModelInfo, Person, Settings } from "@/api/contract";
import { LimitsSentence } from "@/components/LimitsSentence";
import { ModelPicker } from "@/components/ModelPicker";
import { PeopleBlank } from "@/components/PeopleBlank";
import styles from "./JobSheet.module.css";

export interface ModelTermsProps {
  settings: Settings;
  models: readonly ModelInfo[];
  gateways: readonly Gateway[];
  limits: LimitsInput;
  model: string | null;
  onModel: (ref: string | null) => void;
  /** Leave both out where the usual reviewer always does it. */
  reviewModel?: string | null;
  onReviewModel?: (ref: string | null) => void;
}

/** "Heron Large does the work and Quarry 2 checks it." */
export function ModelTerms({ settings, models, gateways, limits, model, onModel, reviewModel = null, onReviewModel }: ModelTermsProps) {
  const offered = {
    models,
    gateways,
    organisation: settings.organisation,
    limits: { allow_unknown_price: limits.allow_unknown_price ?? settings.defaults.allow_unknown_price },
  };
  const same = (reviewModel ?? settings.review_model ?? model ?? settings.default_model) === (model ?? settings.default_model);
  return (
    <p className={styles.sentence}>
      <ModelPicker {...offered} label="Model that does the work" value={model} usual={settings.default_model} onChange={onModel} /> does the work
      {onReviewModel && (
        <>
          {" and "}
          <ModelPicker
            {...offered}
            label="Model that checks it"
            value={reviewModel}
            usual={settings.review_model}
            {...(settings.review_model === null && { without: "the same model" })}
            onChange={onReviewModel}
          />{" "}
          checks it
        </>
      )}
      .{onReviewModel && same && <span className="quiet small"> A different model finds more of the mistakes.</span>}
    </p>
  );
}

export interface LimitTermsProps {
  settings: Settings;
  value: LimitsInput;
  onChange: (limits: LimitsInput) => void;
  repeats?: boolean;
}

export function LimitTerms({ settings, value, onChange, repeats = false }: LimitTermsProps) {
  return <LimitsSentence value={value} onChange={onChange} defaults={settings.defaults} organisation={settings.organisation} repeats={repeats} />;
}

export interface PeopleTermsProps {
  people: readonly Person[];
  me: Person | null;
  viewers: readonly string[];
  approvers: readonly string[];
  onChange: (change: { viewers?: string[]; approvers?: string[] }) => void;
}

/** Who else could be let in. Owners see and approve every job, so naming one would change nothing. */
export function othersOf(people: readonly Person[], me: Person | null): Person[] {
  return people.filter((each) => each.id !== me?.id && each.role !== "owner");
}

/** "Besides the owners, nobody can see this job, and nobody may approve what leaves Dobby." */
export function PeopleTerms({ people, me, viewers, approvers, onChange }: PeopleTermsProps) {
  const others = othersOf(people, me);
  const deciders = others.filter((each) => each.role === "approver");
  const seeing = <PeopleBlank label="Who else may see this job?" people={others} value={viewers} nobody="nobody" onChange={(ids) => onChange({ viewers: ids })} />;
  const deciding = <PeopleBlank label="Who else may approve?" people={deciders} value={approvers} nobody="nobody" onChange={(ids) => onChange({ approvers: ids })} />;
  const decidesToo = me?.role === "approver";
  return (
    <p className={styles.sentence}>
      Besides {me?.role === "owner" ? "the owners" : "me and the owners"}, {seeing} can see this job.
      {deciders.length > 0 && (
        <>
          {" "}
          Besides {decidesToo ? "me and the owners" : "the owners"}, {deciding} may approve what leaves Dobby.
        </>
      )}
    </p>
  );
}
