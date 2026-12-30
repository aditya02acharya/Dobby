import type { Gateway, LimitsInput, ModelInfo, Person, Settings } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { LimitsSentence } from "@/components/LimitsSentence";
import { ModelPicker } from "@/components/ModelPicker";
import { PeopleBlank } from "@/components/PeopleBlank";
import { usuallyAllowed } from "@/lib/limits";
import { modelName, whyNot } from "@/lib/models";
import { formatMoney } from "@/lib/money";
import { durationInFull } from "@/lib/time";
import styles from "./JobSheet.module.css";

export interface UsualTermsProps {
  settings: Settings;
  models: readonly ModelInfo[];
  /** Until the first job has ended, the rule that keeps everything in the house is said too. */
  isFirst: boolean;
  onChange: () => void;
}

/** "Heron Large does the work, for up to $12.00 and 3 hours. Change" */
export function UsualTerms({ settings, models, isFirst, onChange }: UsualTermsProps) {
  const { budget_usd: money, working_minutes: minutes } = settings.defaults;
  const most = [money !== null && formatMoney(money), minutes !== null && durationInFull(minutes)].filter(Boolean).join(" and ");
  const asks = usuallyAllowed(settings.organisation, settings.defaults).share !== "allow";
  return (
    <p>
      {settings.default_model ? modelName(settings.default_model, models) : "No model yet"} does the work{most && `, for up to ${most}`}.
      {isFirst && asks && " It asks before anything is sent."} <TextButton onClick={onChange}>Change</TextButton>
    </p>
  );
}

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
  const offered = { models, gateways, organisation: settings.organisation, limits: priceRule(settings, limits) };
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
      .
    </p>
  );
}

const priceRule = (settings: Settings, limits: LimitsInput) => ({ allow_unknown_price: limits.allow_unknown_price ?? settings.defaults.allow_unknown_price });

export interface CannotSeeProps extends Pick<ModelTermsProps, "settings" | "models" | "gateways" | "limits" | "model" | "onModel"> {
  reviewModel: string | null;
  /** "E", or "E and F": pictures that somebody has to look at. */
  pictures: string;
}

/** Said only where neither of the two models of the job can look at a picture. */
export function CannotSee({ settings, models, gateways, limits, model, reviewModel, pictures, onModel }: CannotSeeProps) {
  const works = model ?? settings.default_model;
  const sees = (ref: string | null) => models.find((each) => each.ref === ref)?.vision.value !== false;
  if (sees(works) || sees(reviewModel ?? settings.review_model ?? works)) return null;
  const gatewayOf = ({ gateway_id: id }: ModelInfo) => gateways.find((each) => each.id === id);
  const other = models.find((each) => each.enabled && each.vision.value === true && whyNot(each, settings.organisation, priceRule(settings, limits), gatewayOf(each)) === null);
  return (
    <p>
      <strong>This model cannot see pictures.</strong> {`Nobody will look at ${pictures}. `}
      {other && <TextButton onClick={() => onModel(other.ref)}>{`Use ${other.name} for this job`}</TextButton>}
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
