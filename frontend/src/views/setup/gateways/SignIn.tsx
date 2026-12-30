import type { ReactNode } from "react";
import { useState } from "react";
import type { Gateway, GatewayPreset, SignInMethod } from "@/api/contract";
import { TextButton } from "@/components/Button";
import { Choices, SelectField, TextField } from "@/components/Field";
import type { Draft, Problems } from "./draft";
import { asksForRegion } from "./draft";
import type { Entered } from "./paste";
import styles from "./Provider.module.css";
import { SecretField, SecretFile } from "./SecretField";
import type { Provider } from "./useProvider";

const WAYS: Record<SignInMethod, { label: string; hint?: string }> = {
  key: { label: "With a key" },
  entra: { label: "With Microsoft Entra ID", hint: "Dobby gets tokens as an application, and renews them before they end." },
  oauth: { label: "With another OAuth server", hint: "Such as Okta, Keycloak or Auth0, with an id and a secret for programs." },
  aws: { label: "With an AWS access key" },
  google: { label: "With a service account" },
  none: { label: "It asks for nothing" },
};

/** How the gateway knows Dobby: the choice, where there is one, and what that way needs. */
export function SignIn({ provider }: { provider: Provider }) {
  const { preset, draft, change } = provider;
  if (!preset) return null;
  const ways = (preset.sign_ins ?? []).filter((way) => way !== "none" || !preset.needs_key);
  return (
    <>
      {ways.length > 1 && (
        <Choices
          legend="How does Dobby sign in?"
          value={draft.method}
          onChange={(method) => change({ method })}
          options={ways.map((value) => ({ value, label: WAYS[value].label, hint: WAYS[value].hint }))}
        />
      )}
      <Parts provider={provider} preset={preset} />
    </>
  );
}

interface PartsProps {
  draft: Draft;
  preset: GatewayPreset;
  problems: Problems;
  /** The gateway whose secret stays when none is entered. */
  kept: Gateway | undefined;
  /** Came with the paste, and is not asked for again. */
  given: (field: keyof Entered) => boolean;
  enter: (part: Partial<Entered>) => void;
}

function Parts({ provider, preset }: { provider: Provider; preset: GatewayPreset }) {
  const { draft, problems, stored, heard, enter } = provider;
  const parts: PartsProps = { draft, preset, problems, enter, given: (field) => heard?.given.includes(field) ?? false, kept: provider.kept ? stored : undefined };
  switch (draft.method) {
    case "key":
      return <Key {...parts} />;
    case "aws":
      return <Aws {...parts} />;
    case "google":
      return <Google {...parts} />;
    case "entra":
      return <Entra {...parts} />;
    case "oauth":
      return <OAuth {...parts} />;
    case "none":
      return null;
  }
}

function Key({ draft, preset, problems, kept, given, enter }: PartsProps) {
  if (given("api_key")) return null;
  return (
    <SecretField
      label={preset.key === "custom" ? "Key" : `${preset.name} key`}
      value={draft.entered.api_key}
      onChange={(api_key) => enter({ api_key })}
      stored={kept && (kept.key_hint ? `The stored key ends in ${kept.key_hint}` : "A key is stored")}
      problem={problems.api_key}
    />
  );
}

function Aws({ draft, preset, problems, kept, given, enter }: PartsProps) {
  const { entered } = draft;
  return (
    <>
      <Line label="Access key id" field="access_key_id" hint="It begins with AKIA, or with ASIA if it is temporary." {...{ entered, problems, enter }} />
      {!given("secret_access_key") && (
        <SecretField
          label="Secret access key"
          value={entered.secret_access_key}
          onChange={(secret_access_key) => enter({ secret_access_key })}
          stored={kept && "The secret access key is stored"}
          problem={problems.secret_access_key}
        />
      )}
      {entered.access_key_id.trim().startsWith("ASIA") && !given("session_token") && (
        <SecretField
          label="Session token"
          hint="Temporary keys end within hours, and Dobby cannot renew them. A key that starts with AKIA lasts."
          value={entered.session_token}
          onChange={(session_token) => enter({ session_token })}
          stored={kept && "The session token is stored"}
          problem={problems.session_token}
        />
      )}
      {asksForRegion(draft, preset) && <Line label="AWS region" field="region" hint="This address does not say it." {...{ entered, problems, enter }} />}
    </>
  );
}

function Google({ draft, problems, kept, given, enter }: PartsProps) {
  if (given("service_account")) return null;
  return (
    <SecretFile
      label="JSON key of the service account"
      hint="Google Cloud console, IAM, Service accounts, Keys. The account needs the role Vertex AI User."
      accept=".json"
      value={draft.entered.service_account}
      onChange={(service_account) => enter({ service_account })}
      stored={kept && `The key of ${kept.sign_in.account} is stored`}
      problem={problems.service_account}
    />
  );
}

function Entra({ draft, problems, kept, given, enter }: PartsProps) {
  const { entered } = draft;
  const storedCertificate = kept?.sign_in.uses_certificate ?? false;
  const [byCertificate, setByCertificate] = useState(storedCertificate || entered.certificate !== "");
  const other = (
    <TextButton
      onClick={() => {
        enter({ client_secret: "", certificate: "" });
        setByCertificate(!byCertificate);
      }}
    >
      {byCertificate ? "Use a client secret instead" : "Use a certificate instead"}
    </TextButton>
  );
  return (
    <>
      <Line label="Tenant id" field="tenant_id" hint="The directory id on the application's page in Entra, or the domain name." {...{ entered, problems, enter }} />
      <Line label="Application id" field="client_id" hint="The client id of the application that Dobby signs in as." {...{ entered, problems, enter }} />
      {!given("client_secret") && !given("certificate") && (
        <div className={styles.proof}>
          {byCertificate ? (
            <SecretFile
              label="Certificate"
              hint="A PEM file with the private key and the certificate."
              accept=".pem,.key,.crt,.cer"
              value={entered.certificate}
              onChange={(certificate) => enter({ certificate })}
              stored={storedCertificate ? "The certificate is stored" : undefined}
              problem={problems.client_secret && !kept ? "Choose the file of the certificate, or paste its text." : undefined}
            />
          ) : (
            <SecretField
              label="Client secret"
              hint="Its value, not its id. It is stored encrypted, and never shown again."
              value={entered.client_secret}
              onChange={(client_secret) => enter({ client_secret })}
              stored={kept && !storedCertificate ? "The secret is stored" : undefined}
              problem={problems.client_secret}
            />
          )}
          {other}
        </div>
      )}
      <Line label="Scope" field="scope" hint={
          <>
            The application id URI of the gateway, with <span className={styles.exact}>/.default</span> at the end. For Azure itself it is{" "}
            <span className={styles.exact}>https://ai.azure.com/.default</span>
          </>
        } {...{ entered, problems, enter }} />
      <details className={styles.more} open={entered.cloud !== "public" || entered.secret_ends_on !== "" || undefined}>
        <summary>{byCertificate ? "Microsoft's other clouds" : "The last day of the secret, and Microsoft's other clouds"}</summary>
        <div className={styles.fields}>
          {!byCertificate && <Ends entered={entered} enter={enter} />}
          <SelectField
            label="Cloud"
            value={entered.cloud}
            onChange={(cloud) => enter({ cloud })}
            options={[
              { value: "public", label: "Microsoft's public cloud" },
              { value: "us_government", label: "US government" },
              { value: "china", label: "China, run by 21Vianet" },
            ]}
          />
        </div>
      </details>
    </>
  );
}

function OAuth({ draft, problems, kept, enter }: PartsProps) {
  const { entered } = draft;
  return (
    <>
      <Line label="Address of the token server" field="token_url" hint="The whole address, such as https://login.example.com/oauth2/token." {...{ entered, problems, enter }} />
      <Line label="Client id" field="client_id" {...{ entered, problems, enter }} />
      <SecretField
        label="Client secret"
        value={entered.client_secret}
        onChange={(client_secret) => enter({ client_secret })}
        stored={kept && "The secret is stored"}
        problem={problems.client_secret}
      />
      <Line label="Scope" field="scope" hint="If the server asks for one." {...{ entered, problems, enter }} />
      <Line label="Audience" field="audience" hint="If the server asks for one, as Auth0 does." {...{ entered, problems, enter }} />
      <Ends entered={entered} enter={enter} />
    </>
  );
}

interface LineProps extends Pick<PartsProps, "problems" | "enter"> {
  entered: Entered;
  label: string;
  field: keyof Entered;
  hint?: ReactNode;
}

function Line({ label, field, hint, entered, problems, enter }: LineProps) {
  return (
    <TextField
      label={label}
      hint={hint}
      autoComplete="off"
      spellCheck={false}
      value={entered[field]}
      onChange={(event) => enter({ [field]: event.target.value })}
      problem={problems[field]}
    />
  );
}

function Ends({ entered, enter }: Pick<LineProps, "entered" | "enter">) {
  return (
    <TextField
      label="Last day of the secret"
      hint="If you know it, Dobby reminds you a month before."
      type="date"
      value={entered.secret_ends_on}
      onChange={(event) => enter({ secret_ends_on: event.target.value })}
    />
  );
}
