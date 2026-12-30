import type { ModelInfo, OrganisationPolicy, Settings, SettingsInput } from "@/api/contract";
import { useModels, useSaveSettings, useSettings } from "@/api/setup";
import { Loaded } from "@/components/Loaded";
import { Section } from "@/components/Page";
import { Problem } from "@/components/Said";
import { BlankChoice, BlankText } from "@/components/Blank";
import { formatMoney } from "@/lib/money";
import { zones, zoneWords } from "@/lib/zones";
import { OwnersOnly } from "../OwnersOnly";
import styles from "../Setup.module.css";
import { readAmount, readWhole } from "./bounds";
import { ModelsBlank, SitesBlank } from "./ListBlank";
import { PermissionTable } from "./PermissionTable";

export function LimitsPart() {
  const settings = useSettings();
  const models = useModels();
  const save = useSaveSettings();
  return (
    <Loaded query={settings} reading="Reading your limits">
      {(current) => (
        <OwnersOnly>
          <p className={styles.lead}>
            Dobby’s code holds these limits, not its models. Nothing it reads, learns or is told in a job can widen them.
          </p>
          {save.error && <Problem error={save.error} />}
          <Section title="For everyone, always">
            <Organisation settings={current} models={models.data ?? []} onChange={(next) => save.mutate(next)} />
          </Section>
          <Section title="What a new job starts with">
            <NewJobs settings={current} onChange={(next) => save.mutate(next)} />
          </Section>
          <Section title="What Dobby may do without asking">
            <PermissionTable settings={current} onChange={(next) => save.mutate(next)} />
          </Section>
        </OwnersOnly>
      )}
    </Loaded>
  );
}

interface PartProps {
  settings: Settings;
  onChange: (settings: SettingsInput) => void;
}

const orNull = (text: string) => (text === "" ? null : text);
const money = (amount: string | null) => (amount === null ? "" : formatMoney(amount));

function Organisation({ settings, models, onChange }: PartProps & { models: readonly ModelInfo[] }) {
  const { organisation } = settings;
  const change = (next: Partial<OrganisationPolicy>) => onChange({ ...settings, organisation: { ...organisation, ...next } });
  const days = (label: string, field: "job_retention_days" | "memory_retention_days") => {
    const kept = organisation[field];
    return (
      <>
        <BlankText
          label={label}
          set
          inputMode="numeric"
          value={kept === null ? "" : String(kept)}
          placeholder="any number of"
          read={readWhole(1, 36_500, "days", true)}
          onChange={(text) => change({ [field]: text === "" ? null : Number(text) })}
        />{" "}
        days
      </>
    );
  };
  return (
    <div className={styles.sentences}>
      <p>
        One job may cost at most{" "}
        <BlankText
          label="Most that one job may cost, in dollars"
          set
          inputMode="decimal"
          placeholder="any amount"
          value={money(organisation.max_job_usd)}
          read={readAmount()}
          onChange={(text) => change({ max_job_usd: orNull(text) })}
        />
        , and all jobs together at most{" "}
        <BlankText
          label="Most that all jobs may cost in a day, in dollars"
          set
          inputMode="decimal"
          placeholder="any amount"
          value={money(organisation.max_day_usd)}
          read={readAmount()}
          onChange={(text) => change({ max_day_usd: orNull(text) })}
        />{" "}
        a day. A day ends at midnight in{" "}
        <BlankChoice
          label="Time zone"
          set
          value={settings.timezone}
          options={zones([settings.timezone]).map((zone) => ({ value: zone, label: zoneWords(zone) }))}
          onChange={(timezone) => onChange({ ...settings, timezone })}
        />
        .
      </p>
      <p>
        Dobby works on up to{" "}
        <BlankText
          label="Jobs at the same time"
          set
          inputMode="numeric"
          value={String(settings.max_parallel_jobs)}
          read={readWhole(1, 16, "jobs")}
          onChange={(text) => onChange({ ...settings, max_parallel_jobs: Number(text) })}
        />{" "}
        {settings.max_parallel_jobs === 1 ? "job" : "jobs"} at the same time, and gives each up to{" "}
        <BlankText
          label="Assistants for each job"
          set
          inputMode="numeric"
          value={String(settings.max_assistants)}
          read={readWhole(0, 8, "assistants")}
          onChange={(text) => onChange({ ...settings, max_assistants: Number(text) })}
        />{" "}
        {settings.max_assistants === 1 ? "assistant" : "assistants"}.
      </p>
      <p>
        Jobs may use{" "}
        <ModelsBlank value={organisation.allowed_models} models={models} onChange={(allowed_models) => change({ allowed_models })} />
        . Gateways that may train on your data are{" "}
        <BlankChoice
          label="Gateways that may train on your data"
          set
          value={organisation.require_no_training ? "private" : "any"}
          options={[
            { value: "private", label: "left out" },
            { value: "any", label: "allowed" },
          ]}
          onChange={(choice) => change({ require_no_training: choice === "private" })}
        />
        . Jobs may read{" "}
        <SitesBlank
          label="Sites that jobs may read"
          hint="One on each line, such as gov.uk. Leave it empty for any site."
          none="any site"
          value={organisation.allowed_domains}
          onChange={(allowed_domains) => change({ allowed_domains })}
        />
        , but never{" "}
        <SitesBlank
          label="Sites that jobs may never read"
          hint="One on each line. Everything below a site counts too."
          none="a site you name"
          value={organisation.blocked_domains}
          onChange={(blocked_domains) => change({ blocked_domains })}
        />
        .
      </p>
      <p>
        Finished jobs and their files are kept for {days("Days to keep finished jobs", "job_retention_days")}, and what was
        learned from them for {days("Days to keep what was learned", "memory_retention_days")}. Dobby{" "}
        <BlankChoice
          label="Learning from jobs"
          set
          value={settings.learn_from_jobs ? "yes" : "no"}
          options={[
            { value: "yes", label: "suggests lessons from finished jobs" },
            { value: "no", label: "learns nothing from finished jobs" },
          ]}
          onChange={(choice) => onChange({ ...settings, learn_from_jobs: choice === "yes" })}
        />
        .
      </p>
    </div>
  );
}

const TIMES = [30, 60, 120, 240, 480];
const timeWords = (minutes: number) => (minutes < 60 || minutes % 60 !== 0 ? `${minutes} minutes` : minutes === 60 ? "1 hour" : `${minutes / 60} hours`);

function NewJobs({ settings, onChange }: PartProps) {
  const { defaults, organisation } = settings;
  const change = (next: Partial<Settings["defaults"]>) => onChange({ ...settings, defaults: { ...defaults, ...next } });
  const minutes = [...new Set([...TIMES, ...(defaults.working_minutes === null ? [] : [defaults.working_minutes])])].toSorted((a, b) => a - b);
  return (
    <div className={styles.sentences}>
      <p>
        A new job may spend up to{" "}
        <BlankText
          label="What a new job may spend, in dollars"
          set
          inputMode="decimal"
          placeholder="any amount"
          value={money(defaults.budget_usd)}
          read={readAmount(organisation.max_job_usd)}
          onChange={(text) => change({ budget_usd: orNull(text) })}
        />{" "}
        and work for up to{" "}
        <BlankChoice
          label="Working time of a new job"
          set
          value={String(defaults.working_minutes)}
          options={[
            ...minutes.map((each) => ({ value: String(each), label: timeWords(each) })),
            { value: "null", label: "as long as it takes" },
          ]}
          onChange={(choice) => change({ working_minutes: choice === "null" ? null : Number(choice) })}
        />
        . It uses{" "}
        <BlankChoice
          label="Sources of a new job"
          set
          value={defaults.source_mode}
          options={[
            { value: "open", label: "the web and the files supplied" },
            { value: "supplied_only", label: "only the files supplied" },
          ]}
          onChange={(source_mode) => change({ source_mode })}
        />
        . Models whose price is not known are{" "}
        <BlankChoice
          label="Models without a known price"
          set
          value={defaults.allow_unknown_price ? "yes" : "no"}
          options={[
            { value: "no", label: "left out" },
            { value: "yes", label: "allowed" },
          ]}
          onChange={(choice) => change({ allow_unknown_price: choice === "yes" })}
        />
        . A firm limit cannot hold for them.
      </p>
      <p className="quiet">Whoever starts a job can choose other limits for it, within the ones above.</p>
    </div>
  );
}
