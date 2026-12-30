import { TextButton } from "@/components/Button";
import { Choices, TextArea, TextField, Tick } from "@/components/Field";
import { useSettings } from "@/api/setup";
import { needsPromise } from "@/lib/models";
import { addressOf, asksForAddress, placeOf } from "./draft";
import styles from "./Provider.module.css";
import { SignIn } from "./SignIn";
import type { Provider } from "./useProvider";

/** Where it is. A service with one address for everyone needs nothing here. */
export function Place({ provider }: { provider: Provider }) {
  const { preset, draft, problems, change } = provider;
  if (!preset) return null;
  if (draft.address === null && (preset.fields ?? []).length > 0) {
    return (preset.fields ?? []).map(({ name, label, example, required }) => (
      <TextField
        key={name}
        label={label}
        hint={required ? `Such as ${example}. It is where your account may use the models.` : `Such as ${example}. ${name === "project" ? "Leave it empty to use the one in the file." : ""}`}
        autoComplete="off"
        spellCheck={false}
        value={placeOf(draft, preset, name)}
        onChange={(event) => change({ place: { ...draft.place, [name]: event.target.value } })}
        problem={problems[`place.${name}`]}
      />
    ));
  }
  return asksForAddress(draft, preset) ? <AddressField provider={provider} /> : null;
}

function AddressField({ provider }: { provider: Provider }) {
  const { preset, draft, problems, change } = provider;
  if (!preset) return null;
  return (
    <TextField
      label="Address"
      hint={preset.address_example ? `It looks like ${preset.address_example}` : undefined}
      inputMode="url"
      autoComplete="off"
      spellCheck={false}
      value={addressOf(draft, preset)}
      onChange={(event) => change({ address: event.target.value })}
      problem={problems.address}
    />
  );
}

/** Dobby can ask some services not to train on the data. About the others a person has to say it. */
export function YourData({ provider }: { provider: Provider }) {
  const { preset, draft, problems, change } = provider;
  const required = useSettings().data?.organisation.require_no_training ?? false;
  if (!preset || preset.on_own_machine) return null;
  if (!needsPromise(preset)) {
    return (
      <fieldset>
        <legend className={styles.label}>Your data</legend>
        <Tick
          label="Only providers that do not train on it"
          hint="Dobby asks for this with every request."
          checked={draft.noTraining ?? true}
          onChange={(event) => change({ noTraining: event.target.checked })}
        />
        <Tick
          label="Only providers that keep nothing after answering"
          hint="There are fewer of them, so there are fewer models."
          checked={draft.zeroRetention}
          onChange={(event) => change({ zeroRetention: event.target.checked })}
        />
      </fieldset>
    );
  }
  return (
    <div className={styles.data}>
      <Choices
        legend={`Does ${preset.key === "custom" ? "this gateway" : preset.name} train on what you send?`}
        value={draft.noTraining === null ? null : draft.noTraining ? "no" : "yes"}
        onChange={(answer) => change({ noTraining: answer === "no" })}
        options={[
          { value: "no", label: "No, not under my agreement with it" },
          { value: "yes", label: "It may, or I do not know" },
        ]}
      />
      <p className="quiet small">{preset.privacy || "Dobby cannot check this, so look at its terms."}</p>
      {draft.noTraining === false && required && (
        <p className={styles.warning}>Your organisation requires a service that does not. No job can use this one until an owner changes that under Setup, Limits.</p>
      )}
      {problems.noTraining && (
        <p className={styles.problem} role="alert">
          {problems.noTraining}
        </p>
      )}
    </div>
  );
}

/** What is right as it is for nearly everybody. */
export function More({ provider }: { provider: Provider }) {
  const { preset, draft, problems, name, change } = provider;
  if (!preset) return null;
  const placed = (preset.fields ?? []).length > 0;
  const own = preset.on_own_machine ?? false;
  const needsLook = problems.headers !== undefined || problems.secretHeaders !== undefined || problems.api_key !== undefined || (own && draft.method !== "none");
  const rows = draft.secretHeaders;
  const setRow = (at: number, part: Partial<(typeof rows)[number]>) =>
    change({ secretHeaders: rows.map((row, index) => (index === at ? { ...row, ...part } : row)) });
  return (
    <details className={styles.more} open={needsLook || draft.headers !== "" || rows.length > 0 || undefined}>
      <summary>{own ? "Name, sign-in and headers" : asksForAddress(draft, preset) || placed ? "Name and headers" : "Name, address and headers"}</summary>
      <div className={styles.fields}>
        {own && <SignIn provider={provider} />}
        <TextField label="Name" hint="As it stands in lists." maxLength={100} value={draft.name ?? ""} placeholder={name} onChange={(event) => change({ name: event.target.value })} />
        {!asksForAddress(draft, preset) && !placed && <AddressField provider={provider} />}
        <TextArea
          label="Headers"
          hint="If the gateway asks for some. One on each line, such as X-Team: Fleet. Everyone who signs in to Dobby can read them."
          rows={2}
          spellCheck={false}
          value={draft.headers}
          onChange={(event) => change({ headers: event.target.value })}
          problem={problems.headers}
        />
        <fieldset className={styles.secretHeaders}>
          <legend className={styles.label}>Secret headers</legend>
          <p className="quiet small">Sent beside the sign-in, such as Ocp-Apim-Subscription-Key at Azure API Management. They are stored encrypted, and never shown again.</p>
          {rows.map((row, index) => (
            // oxlint-disable-next-line react/no-array-index-key -- a row has nothing else until it is named
            <div key={index} className={styles.pair}>
              <TextField label="Name of the header" value={row.name} readOnly={row.stored} spellCheck={false} autoComplete="off" onChange={(event) => setRow(index, { name: event.target.value })} />
              <TextField
                label="Its value"
                type="password"
                autoComplete="off"
                value={row.value}
                placeholder={row.stored ? "Stored. Leave empty to keep it" : ""}
                onChange={(event) => setRow(index, { value: event.target.value })}
              />
              <TextButton aria-label={`Leave out ${row.name || "this header"}`} onClick={() => change({ secretHeaders: rows.filter((_, each) => each !== index) })}>
                Leave out
              </TextButton>
            </div>
          ))}
          {problems.secretHeaders && (
            <p className={styles.problem} role="alert">
              {problems.secretHeaders}
            </p>
          )}
          <TextButton onClick={() => change({ secretHeaders: [...rows, { name: "", value: "", stored: false }] })}>Add a secret header</TextButton>
        </fieldset>
      </div>
    </details>
  );
}
