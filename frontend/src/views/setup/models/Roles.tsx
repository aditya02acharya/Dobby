import type { Gateway, ModelInfo, Settings, SettingsInput } from "@/api/contract";
import { BlankChoice } from "@/components/Blank";
import { ModelPicker } from "@/components/ModelPicker";
import styles from "../Setup.module.css";

export interface RolesProps {
  settings: Settings;
  models: readonly ModelInfo[];
  gateways: readonly Gateway[];
  onChange: (settings: SettingsInput) => void;
}

type Role = "default_model" | "review_model" | "small_model";

/** Which model does what, as a sentence with blanks. */
export function Roles({ settings, models, gateways, onChange }: RolesProps) {
  const blank = (role: Role, label: string, without: string) => (
    <ModelPicker
      label={label}
      value={settings[role]}
      usual={null}
      without={without}
      models={models}
      gateways={gateways}
      organisation={settings.organisation}
      limits={settings.defaults}
      onChange={(ref) => onChange({ ...settings, [role]: ref })}
    />
  );
  const judge = settings.review_model ?? settings.default_model;
  return (
    <div className={styles.roles}>
      <p className={styles.sentence}>
        Work is done by {blank("default_model", "Model that does the work", "a model you choose")}.{" "}
        {judge === settings.default_model ? "The evidence is judged by" : "A different model,"}{" "}
        <span className={styles.held}>
          {blank("review_model", "Model that judges the evidence", "the same model")}
          {judge === settings.default_model ? "." : ","}
        </span>
        {judge !== settings.default_model && " judges the evidence."}{" "}
        {settings.small_model === null ? "Requests are sorted and summaries written by" : ""}{" "}
        {blank("small_model", "Model that sorts requests and writes summaries", "the model that does the work")}
        {settings.small_model === null ? "." : " sorts requests and writes summaries."}
      </p>
      <p className="quiet">
        These are the defaults for new jobs, and any job can use others.{" "}
        {judge === settings.default_model && "A different model finds more of the mistakes that the first one makes. "}
        If one is unavailable, Dobby{" "}
        <BlankChoice
          label="If a model is unavailable"
          set
          value={settings.defaults.model_locked ? "ask" : "switch"}
          options={[
            { value: "ask", label: "asks before it switches" },
            { value: "switch", label: "goes on with a similar one" },
          ]}
          onChange={(choice) => onChange({ ...settings, defaults: { ...settings.defaults, model_locked: choice === "ask" } })}
        />
        .
      </p>
    </div>
  );
}
